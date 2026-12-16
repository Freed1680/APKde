#include "android_engine_bootstrap.hpp"

#include <android/asset_manager.h>

namespace apkde::bootstrap {
namespace {

class AndroidAssetStream final : public AssetStream {
public:
    explicit AndroidAssetStream(AAsset* asset) : asset_(asset) {}
    ~AndroidAssetStream() override {
        if (asset_ != nullptr) {
            AAsset_close(asset_);
        }
    }

    std::int64_t length() const override {
        return static_cast<std::int64_t>(AAsset_getLength64(asset_));
    }

    std::ptrdiff_t read(void* destination, std::size_t capacity) override {
        return static_cast<std::ptrdiff_t>(AAsset_read(asset_, destination, capacity));
    }

private:
    AAsset* asset_;
};

}  // namespace

AndroidAssetProvider::AndroidAssetProvider(AAssetManager* manager) : manager_(manager) {}

std::unique_ptr<AssetStream> AndroidAssetProvider::open_stream(const std::string& asset_name) {
    if (manager_ == nullptr) {
        return nullptr;
    }
    AAsset* asset = AAssetManager_open(manager_, asset_name.c_str(), AASSET_MODE_STREAMING);
    if (asset == nullptr) {
        return nullptr;
    }
    return std::make_unique<AndroidAssetStream>(asset);
}

}  // namespace apkde::bootstrap
