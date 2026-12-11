"""Export only the minimum denylist from a stopped pre-Studio installation."""
from pathlib import Path
import argparse
import sys
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from engine import core,history


def main():
    parser=argparse.ArgumentParser(description="Kapatılmış kanal dizininden tekrar engeli hazırla")
    parser.add_argument("source",type=Path)
    args=parser.parse_args()
    folder=root/"temp"
    if folder.is_symlink():
        raise ValueError("temp dizini bağlantı olamaz.")
    deny=history.read_source(args.source)
    for slug,content in deny.items():
        print(slug,content["count"])
    core.write(folder/"cutover.json",deny)
    print("temp/cutover.json")


if __name__=="__main__":
    main()

