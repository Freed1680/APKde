#include "android_engine_bootstrap.hpp"

#include <cassert>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <vector>
#include <unistd.h>

using apkde::bootstrap::AssetProvider;
using apkde::bootstrap::AssetStream;
using apkde::bootstrap::SeedStatus;

namespace {

class MemoryAsset final : public AssetStream {
public:
    explicit MemoryAsset(std::string bytes) : bytes_(bytes) {}
    std::int64_t length() const override {
        return static_cast<std::int64_t>(bytes_.size());
    }
    std::ptrdiff_t read(void* destination, std::size_t capacity) override {
        const std::size_t remaining = bytes_.size() - offset_;
        const std::size_t count = remaining < capacity ? remaining : capacity;
        if (count != 0) {
            std::memcpy(destination, bytes_.data() + offset_, count);
            offset_ += count;
        }
        return static_cast<std::ptrdiff_t>(count);
    }

private:
    std::string bytes_;
    std::size_t offset_ = 0;
};

class MemoryProvider final : public AssetProvider {
public:
    explicit MemoryProvider(std::string bytes) : bytes_(std::move(bytes)) {}
    std::unique_ptr<AssetStream> open_stream(const std::string& name) override {
        if (missing_ || name != "pipeline-seed.list") {
            return nullptr;
        }
        return std::make_unique<MemoryAsset>(bytes_);
    }
    void set_missing(bool missing) { missing_ = missing; }

private:
    std::string bytes_;
    bool missing_ = false;
};

std::string read_file(const std::filesystem::path& path) {
    std::FILE* file = std::fopen(path.c_str(), "rb");
    assert(file != nullptr);
    std::string result;
    char buffer[128];
    std::size_t count = 0;
    while ((count = std::fread(buffer, 1, sizeof(buffer), file)) != 0) {
        result.append(buffer, count);
    }
    assert(std::fclose(file) == 0);
    return result;
}

void write_file(const std::filesystem::path& path, const std::string& bytes) {
    std::FILE* file = std::fopen(path.c_str(), "wb");
    assert(file != nullptr);
    assert(std::fwrite(bytes.data(), 1, bytes.size(), file) == bytes.size());
    assert(std::fclose(file) == 0);
}

}  // namespace

int main() {
    char temporary_root[] = "/tmp/apkde-bootstrap-XXXXXX";
    char* root_raw = mkdtemp(temporary_root);
    assert(root_raw != nullptr);
    const std::filesystem::path root(root_raw);
    const auto game_dir = root / "game";
    const auto user_dir = root / "userdata";

    unsetenv("GTAV_SAVE_DIR");
    unsetenv("GTAV_VULKAN_CACHE_PATH");
    MemoryProvider provider("verified-pipeline-seed");

    auto result = apkde::bootstrap::prepare_android_engine_paths(
        game_dir.string(), user_dir.string(), &provider);
    assert(result.game_data_directory_ready);
    assert(result.user_data_directory_ready);
    assert(result.shader_cache_directory_ready);
    assert(result.save_dir_environment_configured);
    assert(result.vulkan_cache_environment_available);
    assert(result.seed_status == SeedStatus::Loaded);
    assert(std::string(std::getenv("GTAV_SAVE_DIR")) == user_dir.string());
    assert(std::string(std::getenv("GTAV_VULKAN_CACHE_PATH")) ==
           (user_dir / "shader-cache").string());
    assert(read_file(result.seed_path) == "verified-pipeline-seed");
    assert(result.bytes_written == std::string("verified-pipeline-seed").size());

    // The observed engine skips replacement when the existing file has the same size.
    write_file(result.seed_path, "xxxxxxxxxxxxxxxxxxxxx");
    result = apkde::bootstrap::prepare_android_engine_paths(
        game_dir.string(), user_dir.string(), &provider);
    assert(result.seed_status == SeedStatus::ExistingSameSize);
    assert(read_file(result.seed_path) == "xxxxxxxxxxxxxxxxxxxxx");

    // Existing GTAV_VULKAN_CACHE_PATH is preserved because the native code uses setenv(..., 0).
    const auto alternate_cache = root / "alternate-cache";
    std::filesystem::create_directories(alternate_cache);
    assert(setenv("GTAV_VULKAN_CACHE_PATH", alternate_cache.c_str(), 1) == 0);
    result = apkde::bootstrap::prepare_android_engine_paths(
        game_dir.string(), (root / "userdata2").string(), &provider);
    assert(result.shader_cache_directory_ready);
    assert(std::string(std::getenv("GTAV_VULKAN_CACHE_PATH")) == alternate_cache.string());
    assert(result.seed_status == SeedStatus::Loaded);
    assert(read_file(alternate_cache / "grcore-pipelines.bin.list.seed") ==
           "verified-pipeline-seed");

    provider.set_missing(true);
    result = apkde::bootstrap::prepare_android_engine_paths(
        game_dir.string(), (root / "userdata3").string(), &provider);
    assert(result.seed_status == SeedStatus::AssetMissing);

    const auto not_a_directory = root / "file";
    write_file(not_a_directory, "x");
    result = apkde::bootstrap::prepare_android_engine_paths(
        not_a_directory.string(), (root / "userdata4").string(), &provider);
    assert(!result.game_data_directory_ready);

    std::filesystem::remove_all(root);
    unsetenv("GTAV_SAVE_DIR");
    unsetenv("GTAV_VULKAN_CACHE_PATH");
    return 0;
}
