// Stream 1080x1920 RGB24 through the approved Ayet gradient and narration plates.
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace {
using Byte = unsigned char;
constexpr int W = 1080, H = 1920, Y = 1050, CH = 475, TagY = 345, FPS = 30;
struct Cue { int start, end, id, lesson; };

template<typename T>
void load(const std::string& path, std::vector<T>& pixels) {
    std::ifstream file(path, std::ios::binary);
    if (!file.read(reinterpret_cast<char*>(pixels.data()), pixels.size() * sizeof(T)) || file.peek() != EOF)
        throw std::runtime_error("Invalid RGBA plate " + path);
}

// Read one losslessly packed lower third. Never allocate based on file content.
void unpack(const std::string& path, std::vector<std::uint32_t>& pixels) {
    std::ifstream file(path, std::ios::binary);
    size_t position = 0;
    while (position < pixels.size()) {
        std::uint32_t header = 0;
        file.read(reinterpret_cast<char*>(&header), sizeof(header));
        const auto count = header & 0x7fffffffU;
        if (!file || !count || count > pixels.size() - position)
            throw std::runtime_error("Invalid caption run");
        auto* dest = pixels.data() + position;
        if (header & 0x80000000U) {
            std::uint32_t color = 0;
            file.read(reinterpret_cast<char*>(&color), sizeof(color));
            std::fill_n(dest, count, color);
        } else {
            file.read(reinterpret_cast<char*>(dest), count * sizeof(*dest));
        }
        if (!file) throw std::runtime_error("Truncated caption run");
        position += count;
    }
    if (file.peek() != EOF) throw std::runtime_error("Trailing caption data");
}

void paint(Byte* __restrict dest, const Byte* __restrict src, int pixels, int opacity) {
    for (int i = 0; i < pixels; ++i, dest += 3, src += 4) {
        const int a = (src[3] * opacity + 128) >> 8;
        if (!a) continue;
        for (int k = 0; k < 3; ++k)
            dest[k] = (dest[k] * (255 - a) + src[k] * a + 127) / 255;
    }
}

double smooth(double x) {
    x = std::clamp(x, 0., 1.);
    return x * x * (3 - 2 * x);
}

int run(int argc, char** argv) {
    if (argc < 2) throw std::runtime_error("Usage: overlay <captions directory> [preview frame numbers]");
    const std::string dir = std::string(argv[1]) + "/";
    // A legacy 40-second job has raw lower thirds and no duration sidecar.
    const bool packed = std::filesystem::exists(dir + "frames.txt");
    int frames = 40 * FPS;
    if (packed) {
        std::ifstream input(dir + "frames.txt");
        std::string extra;
        if (!(input >> frames) || frames < 40 * FPS || frames > 90 * FPS || frames % FPS || input >> extra)
            throw std::runtime_error("Invalid frame count");
    }
    std::ifstream index(dir + "captions.txt");
    std::vector<Cue> cues;
    int next = 0, transition = 0;
    while (next < frames) {
        Cue cue{};
        if (!(index >> cue.start >> cue.end >> cue.id >> cue.lesson)
            || cue.id != static_cast<int>(cues.size()) || cue.start != next
            || cue.end <= cue.start || cue.end > frames || cue.lesson < 0 || cue.lesson > 1
            || (cue.lesson && !next) || (!cue.lesson && transition))
            throw std::runtime_error("Invalid caption sequence");
        if (!transition && cue.lesson) transition = cue.start;
        next = cue.end;
        cues.push_back(cue);
    }
    std::string trailing;
    if (!transition || (index >> trailing)) throw std::runtime_error("Incomplete caption sequence");

    // Only one lower third is resident at a time, independent of script length.
    std::vector<Byte> base(W * H * 4), frame(W * H * 3);
    std::vector<std::uint32_t> lower(W * CH);
    const auto* rgba = reinterpret_cast<const Byte*>(lower.data());
    load(dir + "base.raw", base);
    int current = -1;
    const int count = argc > 2 ? argc - 2 : frames;
    for (int j = 0; j < count; j++) {
        const int n = argc > 2 ? std::stoi(argv[j + 2]) : j;
        if (n < 0 || n >= frames) throw std::runtime_error("Invalid preview frame");
        const auto& cue = *std::find_if(cues.begin(), cues.end(), [n](const Cue& c) { return n < c.end; });
        if (current != cue.id) {
            const auto path = dir + "cue" + std::to_string(cue.id);
            if (packed) unpack(path + ".rle", lower);
            else load(path + ".raw", lower);
            current = cue.id;
        }
        if (std::fread(frame.data(), 1, frame.size(), stdin) != frame.size())
            throw std::runtime_error("Missing RGB frame " + std::to_string(n));
        paint(frame.data(), base.data(), W * H, 256);
        const double enter = cue.start ? smooth((n - cue.start + 1) / 4.5) : 1.;
        const double leave = smooth((cue.end - n) / (cue.end == frames ? 9. : 2.));
        const int dy = std::lround(12 * (1. - enter));
        paint(frame.data() + 3 * (Y + dy) * W, rgba, W * TagY, std::lround(256 * enter * leave));
        const double tag = n < transition ? smooth((transition - n) / 6.)
            : smooth((n - transition + 1) / 6.) * smooth((frames - n) / 9.);
        paint(frame.data() + 3 * (Y + TagY) * W, rgba + 4 * W * TagY,
              W * (CH - TagY), std::lround(256 * tag));
        if (std::fwrite(frame.data(), 1, frame.size(), stdout) != frame.size())
            throw std::runtime_error("RGB output failed");
    }
    return std::fflush(stdout) ? 1 : 0;
}
}

int main(int argc, char** argv) {
    try { return run(argc, argv); }
    catch (const std::exception& error) {
        std::fprintf(stderr, "overlay: %s\n", error.what());
        return 1;
    }
}
