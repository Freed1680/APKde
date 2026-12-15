#include "ns_memory_layout.hpp"

#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>

static void test_profile(const apkde::ns_memory::LayoutProfile& profile, std::uintptr_t base) {
    using namespace apkde::ns_memory;
    const auto size = required_image_bytes(profile);
    assert(validate_layout(base, size, profile, base + profile.expected_relative_sentinel, 0x1111, 0x2222));
    assert(!validate_layout(base, size - 1, profile, base + profile.expected_relative_sentinel, 0x1111, 0x2222));
    assert(!validate_layout(base, size, profile, 0, 0x1111, 0x2222));
    assert(!validate_layout(base, size, profile, base + profile.expected_relative_sentinel, 0, 0x2222));
    assert(!validate_layout(base, size, profile, base + profile.expected_relative_sentinel, 0x1111, 0));

    std::vector<std::uint8_t> image(size, 0);
    const std::uint64_t sentinel = base + profile.expected_relative_sentinel;
    const std::uint64_t world = 512U * 1024U * 1024U;
    const std::uint64_t world_aux = 7;
    const std::uint64_t graphics = 256U * 1024U * 1024U;
    const std::uint64_t graphics_aux = 9;
    std::memcpy(image.data() + profile.sentinel_offset, &sentinel, sizeof(sentinel));
    std::memcpy(image.data() + profile.world_limit_offset, &world, sizeof(world));
    std::memcpy(image.data() + profile.world_aux_offset, &world_aux, sizeof(world_aux));
    std::memcpy(image.data() + profile.graphics_limit_offset, &graphics, sizeof(graphics));
    std::memcpy(image.data() + profile.graphics_aux_offset, &graphics_aux, sizeof(graphics_aux));

    Snapshot snapshot{};
    assert(read_snapshot(image.data(), image.size(), base, profile, &snapshot));
    assert(snapshot.world_limit == world && snapshot.world_aux == world_aux);
    assert(snapshot.graphics_limit == graphics && snapshot.graphics_aux == graphics_aux);
    assert(update_limits(image.data(), image.size(), base, profile, 1024, 2048));
    assert(!update_limits(image.data(), image.size(), base, profile, 0, 2048));
    assert(read_snapshot(image.data(), image.size(), base, profile, &snapshot));
    assert(snapshot.world_limit == 1024 && snapshot.graphics_limit == 2048);
}

int main() {
    test_profile(apkde::ns_memory::kG161Profile, 0x70000000);
    test_profile(apkde::ns_memory::kGTAVProfile, 0x71000000);
    return 0;
}
