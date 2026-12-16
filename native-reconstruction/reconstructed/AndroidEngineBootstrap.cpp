#include "android_engine_bootstrap.hpp"

#include <array>
#include <cerrno>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

namespace apkde::bootstrap {
namespace {

constexpr mode_t kDirectoryMode = 0775;
constexpr std::size_t kShaderCachePathCapacity = 0x200;
constexpr std::size_t kSeedPathCapacity = 600;
constexpr std::size_t kTemporaryPathCapacity = 0x280;
constexpr std::size_t kReadChunkSize = 0x10000;
constexpr char kSeedAsset[] = "pipeline-seed.list";
constexpr char kSeedFilename[] = "grcore-pipelines.bin.list.seed";

bool ensure_directory(const std::string& path, int* error_number) {
    if (path.empty()) {
        if (error_number != nullptr) {
            *error_number = EINVAL;
        }
        return false;
    }

    if (mkdir(path.c_str(), kDirectoryMode) != 0 && errno != EEXIST) {
        if (error_number != nullptr) {
            *error_number = errno;
        }
        return false;
    }

    struct stat info {};
    if (stat(path.c_str(), &info) != 0) {
        if (error_number != nullptr) {
            *error_number = errno;
        }
        return false;
    }
    if (!S_ISDIR(info.st_mode)) {
        if (error_number != nullptr) {
            *error_number = ENOTDIR;
        }
        return false;
    }
    return true;
}

bool write_seed_atomically(
    AssetStream& asset,
    const std::string& destination,
    std::uint64_t* bytes_written,
    int* error_number) {
    const std::string temporary = destination + ".tmp";
    if (temporary.size() >= kTemporaryPathCapacity) {
        if (error_number != nullptr) {
            *error_number = ENAMETOOLONG;
        }
        return false;
    }

    std::FILE* output = std::fopen(temporary.c_str(), "wb");
    if (output == nullptr) {
        if (error_number != nullptr) {
            *error_number = errno;
        }
        return false;
    }

    bool write_ok = true;
    std::uint64_t total = 0;
    std::array<unsigned char, kReadChunkSize> buffer {};

    for (;;) {
        const std::ptrdiff_t count = asset.read(buffer.data(), buffer.size());
        if (count == 0) {
            break;
        }
        if (count < 0 || static_cast<std::size_t>(count) > buffer.size()) {
            write_ok = false;
            if (error_number != nullptr) {
                *error_number = EIO;
            }
            break;
        }

        const auto requested = static_cast<std::size_t>(count);
        const std::size_t written = std::fwrite(buffer.data(), 1, requested, output);
        total += written;
        if (written != requested) {
            write_ok = false;
            if (error_number != nullptr) {
                *error_number = errno == 0 ? EIO : errno;
            }
            break;
        }
    }

    if (std::fclose(output) != 0) {
        write_ok = false;
        if (error_number != nullptr) {
            *error_number = errno;
        }
    }

    if (write_ok && std::rename(temporary.c_str(), destination.c_str()) == 0) {
        if (bytes_written != nullptr) {
            *bytes_written = total;
        }
        return true;
    }

    if (write_ok && error_number != nullptr) {
        *error_number = errno;
    }
    std::remove(temporary.c_str());
    return false;
}

}  // namespace

InitResult prepare_android_engine_paths(
    const std::string& game_data_directory,
    const std::string& user_data_directory,
    AssetProvider* assets) {
    InitResult result;

    result.game_data_directory_ready =
        ensure_directory(game_data_directory, &result.error_number);
    if (!result.game_data_directory_ready) {
        return result;
    }

    result.user_data_directory_ready =
        ensure_directory(user_data_directory, &result.error_number);
    if (!result.user_data_directory_ready) {
        return result;
    }

    if (setenv("GTAV_SAVE_DIR", user_data_directory.c_str(), 1) != 0) {
        result.error_number = errno;
        return result;
    }
    result.save_dir_environment_configured = true;

    result.shader_cache_path = user_data_directory + "/shader-cache";
    if (result.shader_cache_path.size() >= kShaderCachePathCapacity) {
        result.error_number = ENAMETOOLONG;
        return result;
    }
    result.shader_cache_directory_ready =
        ensure_directory(result.shader_cache_path, &result.error_number);
    if (!result.shader_cache_directory_ready) {
        return result;
    }

    // The original uses overwrite=0: preserve a pre-existing cache path.
    if (setenv("GTAV_VULKAN_CACHE_PATH", result.shader_cache_path.c_str(), 0) != 0) {
        result.error_number = errno;
        return result;
    }

    const char* cache_environment = std::getenv("GTAV_VULKAN_CACHE_PATH");
    if (cache_environment == nullptr || assets == nullptr) {
        return result;
    }
    result.vulkan_cache_environment_available = true;

    const std::string cache_path(cache_environment);
    result.seed_path = cache_path + "/" + kSeedFilename;
    if (result.seed_path.size() >= kSeedPathCapacity) {
        result.seed_status = SeedStatus::Failed;
        result.error_number = ENAMETOOLONG;
        return result;
    }

    std::unique_ptr<AssetStream> asset = assets->open_stream(kSeedAsset);
    if (!asset) {
        result.seed_status = SeedStatus::AssetMissing;
        return result;
    }

    const std::int64_t asset_length = asset->length();
    struct stat existing {};
    if (asset_length >= 0 &&
        stat(result.seed_path.c_str(), &existing) == 0 &&
        existing.st_size == asset_length) {
        result.seed_status = SeedStatus::ExistingSameSize;
        return result;
    }

    if (write_seed_atomically(
            *asset, result.seed_path, &result.bytes_written, &result.error_number)) {
        result.seed_status = SeedStatus::Loaded;
    } else {
        result.seed_status = SeedStatus::Failed;
    }
    return result;
}

}  // namespace apkde::bootstrap
