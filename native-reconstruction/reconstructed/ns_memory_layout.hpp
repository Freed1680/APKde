#pragma once

#include <cstddef>
#include <cstdint>
#include <cstring>

namespace apkde::ns_memory {

struct LayoutProfile {
    const char* engine_soname;
    const char* build_id;
    std::size_t sentinel_offset;
    std::uintptr_t expected_relative_sentinel;
    std::size_t world_limit_offset;
    std::size_t world_aux_offset;
    std::size_t graphics_limit_offset;
    std::size_t graphics_aux_offset;
};

inline constexpr LayoutProfile kG161Profile{
    "libg161.so", "40ee2db13beb1504dd8652e743153dff06e46a9d",
    0x3fdcbd0, 0x318e220, 0x3fdcbd8, 0x3fdcbe0, 0x3fdcbe8, 0x3fdcbf0
};
inline constexpr LayoutProfile kGTAVProfile{
    "libgtav.so", "46cdde8e7217738c7749f76a787b5c74c9f4ef25",
    0x4012090, 0x31b0378, 0x4012098, 0x40120a0, 0x40120a8, 0x40120b0
};

inline constexpr std::size_t required_image_bytes(const LayoutProfile& profile) noexcept {
    return profile.graphics_aux_offset + sizeof(std::uint64_t);
}

struct Snapshot {
    std::uint64_t world_limit;
    std::uint64_t world_aux;
    std::uint64_t graphics_limit;
    std::uint64_t graphics_aux;
};

inline bool validate_layout(std::uintptr_t image_base, std::size_t image_size,
                            const LayoutProfile& profile, std::uint64_t sentinel,
                            std::uint64_t world_pointer, std::uint64_t graphics_pointer) noexcept {
    if (image_base == 0 || image_size < required_image_bytes(profile)) return false;
    if (sentinel != image_base + profile.expected_relative_sentinel) return false;
    return world_pointer != 0 && graphics_pointer != 0;
}

inline bool read_snapshot(const void* image, std::size_t image_size, std::uintptr_t image_base,
                          const LayoutProfile& profile, Snapshot* out) noexcept {
    if (image == nullptr || out == nullptr || image_size < required_image_bytes(profile)) return false;
    const auto* bytes = static_cast<const std::uint8_t*>(image);
    std::uint64_t sentinel = 0, world_pointer = 0, graphics_pointer = 0;
    std::memcpy(&sentinel, bytes + profile.sentinel_offset, sizeof(sentinel));
    std::memcpy(&world_pointer, bytes + profile.world_limit_offset, sizeof(world_pointer));
    std::memcpy(&graphics_pointer, bytes + profile.graphics_limit_offset, sizeof(graphics_pointer));
    if (!validate_layout(image_base, image_size, profile, sentinel, world_pointer, graphics_pointer)) return false;
    std::memcpy(&out->world_limit, bytes + profile.world_limit_offset, sizeof(out->world_limit));
    std::memcpy(&out->world_aux, bytes + profile.world_aux_offset, sizeof(out->world_aux));
    std::memcpy(&out->graphics_limit, bytes + profile.graphics_limit_offset, sizeof(out->graphics_limit));
    std::memcpy(&out->graphics_aux, bytes + profile.graphics_aux_offset, sizeof(out->graphics_aux));
    return true;
}

inline bool update_limits(void* image, std::size_t image_size, std::uintptr_t image_base,
                          const LayoutProfile& profile, std::uint64_t world_limit,
                          std::uint64_t graphics_limit) noexcept {
    if (image == nullptr || world_limit == 0 || graphics_limit == 0 ||
        image_size < required_image_bytes(profile)) return false;
    auto* bytes = static_cast<std::uint8_t*>(image);
    std::uint64_t sentinel = 0, world_pointer = 0, graphics_pointer = 0;
    std::memcpy(&sentinel, bytes + profile.sentinel_offset, sizeof(sentinel));
    std::memcpy(&world_pointer, bytes + profile.world_limit_offset, sizeof(world_pointer));
    std::memcpy(&graphics_pointer, bytes + profile.graphics_limit_offset, sizeof(graphics_pointer));
    if (!validate_layout(image_base, image_size, profile, sentinel, world_pointer, graphics_pointer)) return false;
    std::memcpy(bytes + profile.world_limit_offset, &world_limit, sizeof(world_limit));
    std::memcpy(bytes + profile.graphics_limit_offset, &graphics_limit, sizeof(graphics_limit));
    return true;
}

}  // namespace apkde::ns_memory
