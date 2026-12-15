#include "ns_memory_layout.hpp"

#include <cassert>
#include <cstdint>
#include <cstring>
#include <vector>

int main() {
    using namespace apkde::ns_memory;
    constexpr std::uintptr_t base = 0x70000000;
    constexpr std::size_t size = kRequiredImageBytes;
    assert(validate_layout(base, size, base + kExpectedRelativeSentinel, 0x1111, 0x2222));
    assert(!validate_layout(base, size - 1, base + kExpectedRelativeSentinel, 0x1111, 0x2222));
    assert(!validate_layout(base, size, 0, 0x1111, 0x2222));
    assert(!validate_layout(base, size, base + kExpectedRelativeSentinel, 0, 0x2222));
    assert(!validate_layout(base, size, base + kExpectedRelativeSentinel, 0x1111, 0));

    std::vector<std::uint8_t> image(size, 0);
    const std::uint64_t sentinel = base + kExpectedRelativeSentinel;
    const std::uint64_t world = 512U * 1024U * 1024U;
    const std::uint64_t world_aux = 7;
    const std::uint64_t graphics = 256U * 1024U * 1024U;
    const std::uint64_t graphics_aux = 9;
    std::memcpy(image.data() + kLayoutSentinelOffset, &sentinel, sizeof(sentinel));
    std::memcpy(image.data() + kWorldLimitOffset, &world, sizeof(world));
    std::memcpy(image.data() + kWorldAuxOffset, &world_aux, sizeof(world_aux));
    std::memcpy(image.data() + kGraphicsLimitOffset, &graphics, sizeof(graphics));
    std::memcpy(image.data() + kGraphicsAuxOffset, &graphics_aux, sizeof(graphics_aux));

    Snapshot snapshot{};
    assert(read_snapshot(image.data(), image.size(), base, &snapshot));
    assert(snapshot.world_limit == world && snapshot.world_aux == world_aux);
    assert(snapshot.graphics_limit == graphics && snapshot.graphics_aux == graphics_aux);
    assert(update_limits(image.data(), image.size(), base, 1024, 2048));
    assert(!update_limits(image.data(), image.size(), base, 0, 2048));
    assert(read_snapshot(image.data(), image.size(), base, &snapshot));
    assert(snapshot.world_limit == 1024 && snapshot.graphics_limit == 2048);
    return 0;
}
