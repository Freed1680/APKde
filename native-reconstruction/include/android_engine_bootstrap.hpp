#pragma once

#include <cstddef>
#include <cstdint>
#include <memory>
#include <string>

#ifdef __ANDROID__
struct AAssetManager;
#endif

namespace apkde::bootstrap {

// Abstract streaming access keeps the recovered bootstrap logic host-testable.
class AssetStream {
public:
    virtual ~AssetStream() = default;
    virtual std::int64_t length() const = 0;
    // Returns bytes read, 0 at EOF, or a negative value on error.
    virtual std::ptrdiff_t read(void* destination, std::size_t capacity) = 0;
};

class AssetProvider {
public:
    virtual ~AssetProvider() = default;
    virtual std::unique_ptr<AssetStream> open_stream(const std::string& asset_name) = 0;
};

enum class SeedStatus {
    NotAttempted,
    AssetMissing,
    ExistingSameSize,
    Loaded,
    Failed,
};

struct InitResult {
    bool game_data_directory_ready = false;
    bool user_data_directory_ready = false;
    bool shader_cache_directory_ready = false;
    bool save_dir_environment_configured = false;
    bool vulkan_cache_environment_available = false;
    SeedStatus seed_status = SeedStatus::NotAttempted;
    std::string shader_cache_path;
    std::string seed_path;
    std::uint64_t bytes_written = 0;
    int error_number = 0;
};

// Reconstructed from launcherV2 e161.bin Ghidra pseudocode:
// gtavAndroidEngineMain at ELF VA 0x007e3e44.
// This extracts only the directory/environment/shader-seed setup; it is not
// a replacement for gtavAndroidEngineMain or the proprietary RAGE engine.
InitResult prepare_android_engine_paths(
    const std::string& game_data_directory,
    const std::string& user_data_directory,
    AssetProvider* assets);

#ifdef __ANDROID__
class AndroidAssetProvider final : public AssetProvider {
public:
    explicit AndroidAssetProvider(AAssetManager* manager);
    std::unique_ptr<AssetStream> open_stream(const std::string& asset_name) override;

private:
    AAssetManager* manager_;
};
#endif

}  // namespace apkde::bootstrap
