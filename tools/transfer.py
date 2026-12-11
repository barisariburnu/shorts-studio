"""Encrypt or restore cold Compose volumes by logical name. No hosts are mounted."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess as sp
import sys

ROOT = Path(__file__).resolve().parents[1]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def call(argv, **kwargs):
    """Keep Docker configuration, inspect output and key material out of the logs."""
    return sp.run(argv, check=True, stdout=sp.PIPE, stderr=sp.DEVNULL, **kwargs).stdout


def inventory(compose, restore=False):
    """Join configured services and mount targets to actual stopped containers."""
    config = json.loads(call(compose + ["config", "--format", "json"]))
    ids = call(compose + ["ps", "-a", "-q"]).decode().split()
    require(ids and "studio" in config["services"], "Aynı proje ve Compose dosyasıyla önce create veya stop çalıştırın.")
    services, volumes = {}, {}
    for obj in json.loads(call(["docker", "inspect", *ids])):
        labels = obj["Config"]["Labels"]
        name = labels.get("com.docker.compose.service")
        require(labels.get("com.docker.compose.project") == config["name"] and name in config["services"]
                and name not in services, "Yabancı veya birden çok servis örneği bulundu.")
        require(obj["State"]["Status"] in {"exited", "created"}, "Önce tüm servisleri durdurun.")
        services[name] = obj
        for ref in config["services"][name].get("volumes", []):
            require(ref["type"] == "volume", "Bu araç yalnızca adlandırılmış Docker disklerini taşır.")
            logical = ref["source"]
            require(re.fullmatch(r"[A-Za-z0-9_-]+", logical), "Disk adı uygun değil.")
            mount = [m for m in obj["Mounts"] if m["Destination"] == ref["target"]]
            require(len(mount) == 1 and mount[0]["Type"] == "volume", "Beklenen disk eksik.")
            actual = mount[0]["Name"]
            require(actual == config["volumes"][logical]["name"] == volumes.setdefault(logical, actual),
                    "Compose tanımı ile bağlı diskler farklı.")
    require(services.keys() == config["services"].keys() and volumes.keys() == config["volumes"].keys()
            and len(set(volumes.values())) == len(volumes), "Servis veya disk listesi eksik ya da çakışıyor.")
    require({"studio-data", "studio-login", "match-jobs", "replay-jobs"} <= volumes.keys(),
            "Eksik Studio diskleri. Aynı yeni sürümle taşıyın.")
    if restore:
        flags = [v for v in services["studio"]["Config"]["Env"] if v.startswith("STUDIO_LIVE=")]
        require(flags == ["STUDIO_LIVE=false"], "Hedefi STUDIO_LIVE=false ile oluşturun.")
    for volume in volumes.values():
        require(not call(["docker", "ps", "-q", "--filter", "volume=" + volume]).strip(),
                "Bir diski başka bir konteyner kullanıyor.")
    image = services["studio"]["Image"]
    arch = call(["docker", "image", "inspect", image, "--format", "{{.Os}}/{{.Architecture}}"]).decode().strip()
    # Do not persist Compose configuration, environment variables or credentials.
    versions = {name: obj["Config"]["Image"] for name, obj in services.items()
                if name in {"postiz", "postiz-postgres", "postiz-redis", "temporal",
                            "temporal-postgresql", "temporal-elasticsearch"}}
    return volumes, image, {"format": 1, "platform": arch, "dependencies": versions}


def helper(image, volume, action):
    """Use the local worker image, a single volume, no network and no Docker socket."""
    mount = "type=volume,src=" + volume + ",dst=/cold,volume-nocopy"
    if action != "restore":
        mount += ",readonly"
    args = ["docker", "run", "--rm", "-i", "--network=none", "--read-only", "--user", "0:0",
            "--security-opt=no-new-privileges", "--mount", mount]
    if action == "empty":
        return args + ["--entrypoint", "python3", image, "-c",
                       "import os,sys;sys.exit(int(bool(os.listdir('/cold'))))"]
    params = ["-cpf", "-", "."] if action == "backup" else ["--ignore-zeros", "-xpf", "-"]
    return args + ["--entrypoint", "tar", image, "-C", "/cold", "--numeric-owner", *params]


def pipe(source, dest):
    """Stream large database volumes without placing unencrypted files on the host."""
    with sp.Popen(source, stdout=sp.PIPE, stderr=sp.DEVNULL, stdin=sp.DEVNULL) as proc:
        try:
            sp.run(dest, stdin=proc.stdout, stdout=sp.DEVNULL, stderr=sp.DEVNULL, check=True)
        finally:
            proc.stdout.close()
        require(proc.wait() == 0, "Veri akışı tamamlanamadı. Bu kopyayla yayın başlatmayın.")


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["backup", "restore"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("-p", "--project")
    parser.add_argument("-f", "--file", action="append", default=[])
    args = parser.parse_args()
    backup = args.mode == "backup"
    key, folder = args.key.resolve(), args.folder.resolve()
    require(not any(p.is_relative_to(ROOT) for p in (key, folder)) and not key.is_relative_to(folder),
            "Yedek klasörünü ve ayrı anahtarı repo dışında tutun.")
    os.umask(0o077)
    compose = ["docker", "compose"] + (["-p", args.project] if args.project else [])
    for file in args.file:
        compose += ["-f", file]
    volumes, image, header = inventory(compose, restore=not backup)
    gpg = ["gpg", "--no-options", "--batch", "--no-tty", "--no-symkey-cache", "--pinentry-mode", "loopback",
           "--passphrase-file", str(key)]
    if backup:
        folder.mkdir(mode=0o700)
        if not key.exists():
            with key.open("x") as secret:
                secret.write(secrets.token_hex(32) + "\n")
    require(key.is_file() and key.stat().st_mode & 0o077 == 0 and key.stat().st_size >= 32,
            "Taşıma anahtarını ve yalnız sahibine açık dosya izinlerini kontrol edin.")
    index = str(folder / "manifest.gpg")
    encrypt = gpg + ["--symmetric", "--s2k-count", "4194304", "--cipher-algo", "AES256", "--compress-algo", "none", "--output"]
    decrypt = gpg + ["--decrypt"]
    if backup:
        hashes = {}
        for logical, physical in volumes.items():
            filename = folder / (logical + ".tar.gpg")
            pipe(helper(image, physical, "backup"), encrypt + [str(filename)])
            hashes[logical] = digest(filename)
        require(inventory(compose) == (volumes, image, header), "Aktarım sırasında servisler değişti.")
        call(encrypt + [index], input=json.dumps(dict(header=header, hashes=hashes)).encode())
    else:
        snapshot = json.loads(call(decrypt + [index]))
        require(snapshot["header"] == header and snapshot["hashes"].keys() == volumes.keys(),
                "Sürüm, mimari veya diskler kaynakla eşleşmiyor.")
        for logical, physical in volumes.items():
            require(digest(folder / (logical + ".tar.gpg")) == snapshot["hashes"][logical],
                    "Arşiv bütünlüğü geçersiz.")
            try:
                call(helper(image, physical, "empty"), stdin=sp.DEVNULL)
            except sp.CalledProcessError:
                raise ValueError(f"Boş olduğu doğrulanamayan disk: {logical}") from None
        for logical, physical in volumes.items():
            pipe(decrypt + [str(folder / (logical + ".tar.gpg"))], helper(image, physical, "restore"))
    print(f"{len(volumes)} disk aktarıldı. Servisler başlatılmadı.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, sp.CalledProcessError, ValueError, KeyError, TypeError) as exc:
        print(str(exc) if type(exc) is ValueError else "Aktarım başarısız. Docker, GnuPG, disk ve izinleri denetleyin.",
              file=sys.stderr)
        sys.exit(1)

