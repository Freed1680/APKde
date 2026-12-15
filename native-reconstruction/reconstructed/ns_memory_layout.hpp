#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace apkde::ns_memory {
inline constexpr std::size_t kLayoutSentinelOffset = 0x3fdcbd0;
inline constexpr std::size_t kWorldLimitOffset = 0x3fdcbd8;
inline constexpr std::size_t kWorldAuxOffset = 0x3fdcbe0;
inline constexpr std::size_t kGraphicsLimitOffset = 0x3fdcbe8;
inline constexpr std::size_t kGraphicsAuxOffset = 0x3fdcbf0;
inline constexpr std::uintptr_t kExpectedRelativeSentinel = 0x318e220;
inline constexpr std::size_t kRequiredImageBytes = kGraphicsAuxOffset + sizeof(std::uint64_t);

struct Snapshot {
    std::uint64_t world_limit;
    std::uint64_t world_aux;
    std::uint64_t graphics_limit;
    std::uint64_t graphics_aux;
};

inline bool validate_layout(std::uintptr_t image_base, std::size_t image_size,
                            std::uint64_t sentinel, std::uint64_t world_pointer,
                            std::uint64_t graphics_pointer) noexcept {
    if (image_base == 0 || image_size < kRequiredImageBytes) return false;
    if (sentinel != image_base + kExpectedRelativeSentinel) return false;
    return world_pointer != 0 && graphics_pointer != 0;
}

inline bool read_snapshot(const void* image, std::size_t image_size,
                          std::uintptr_t image_base, Snapshot* out) noexcept {
    if (image == nullptr || out == nullptr || image_size < kRequiredImageBytes) return false;
    const auto* bytes = static_cast<const std::uint8_t*>(image);
    std::uint64_t sentinel = 0, world_pointer = 0, graphics_pointer = 0;
    std::memcpy(&sentinel, bytes + kLayoutSentinelOffset, sizeof(sentinel));
    std::memcpy(&world_pointer, bytes + kWorldLimitOffset, sizeof(world_pointer));
    std::memcpy(&graphics_pointer, bytes + kGraphicsLimitOffset, sizeof(graphics_pointer));
    if (!validate_layout(image_base, image_size, sentinel, world_pointer, graphics_pointer)) return false;
    std::memcpy(&out->world_limit, bytes + kWorldLimitOffset, sizeof(out->world_limit));
    std::memcpy(&out->world_aux, bytes + kWorldAuxOffset, sizeof(out->world_aux));
    std::memcpy(&out->graphics_limit, bytes + kGraphicsLimitOffset, sizeof(out->graphics_limit));
    std::memcpy(&out->graphics_aux, bytes + kGraphicsAuxOffset, sizeof(out->graphics_aux));
    return true;
}

inline bool update_limits(void* image, std::size_t image_size, std::uintptr_t image_base,
                          std::uint64_t world_limit, std::uint64_t graphics_limit) noexcept {
    if (image == nullptr || world_limit == 0 || graphics_limit == 0 ||
        image_size < kRequiredImageBytes) return false;
    auto* bytes = static_cast<std::uint8_t*>(image);
    std::uint64_t sentinel = 0, world_pointer = 0, graphics_pointer = 0;
    std::memcpy(&sentinel, bytes + kLayoutSentinelOffset, sizeof(sentinel));
    std::memcpy(&world_pointer, bytes + kWorldLimitOffset, sizeof(world_pointer));
    std::memcpy(&graphics_pointer, bytes + kGraphicsLimitOffset, sizeof(graphics_pointer));
    if (!validate_layout(image_base, image_size, sentinel, world_pointer, graphics_pointer)) return false;
    std::memcpy(bytes + kWorldLimitOffset, &world_limit, sizeof(world_limit));
    std::memcpy(bytes + kGraphicsLimitOffset, &graphics_limit, sizeof(graphics_limit));
    return true;
}
}  // namespace apkde::ns_memory
