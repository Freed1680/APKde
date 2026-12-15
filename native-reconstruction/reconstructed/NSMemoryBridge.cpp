#include "ns_memory_layout.hpp"

#include <jni.h>
#include <link.h>
#include <malloc.h>
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <limits>

namespace {
using apkde::ns_memory::Snapshot;
constexpr char kEngineSoname[] = "libg161.so";
constexpr char kExpectedBuildId[] = "40ee2db13beb1504dd8652e743153dff06e46a9d";
constexpr int kObservedMalloptPrimary = -104;
constexpr int kObservedMalloptFallback = -101;

struct EngineImage {
    std::uintptr_t base = 0;
    std::size_t size = 0;
    const ElfW(Phdr)* headers = nullptr;
    ElfW(Half) header_count = 0;
};

bool has_expected_build_id(const dl_phdr_info* info) {
    for (ElfW(Half) i = 0; i < info->dlpi_phnum; ++i) {
        const auto& ph = info->dlpi_phdr[i];
        if (ph.p_type != PT_NOTE || ph.p_memsz < sizeof(ElfW(Nhdr))) continue;
        const auto* cursor = reinterpret_cast<const std::uint8_t*>(info->dlpi_addr + ph.p_vaddr);
        const auto* end = cursor + ph.p_memsz;
        while (cursor + sizeof(ElfW(Nhdr)) <= end) {
            ElfW(Nhdr) note{};
            std::memcpy(&note, cursor, sizeof(note));
            cursor += sizeof(note);
            const std::size_t name_size = (note.n_namesz + 3U) & ~std::size_t(3U);
            const std::size_t desc_size = (note.n_descsz + 3U) & ~std::size_t(3U);
            if (cursor + name_size + desc_size > end) break;
            const auto* name = cursor;
            const auto* desc = cursor + name_size;
            if (note.n_type == NT_GNU_BUILD_ID && note.n_namesz >= 3 &&
                std::memcmp(name, "GNU", 3) == 0) {
                static constexpr char hex[] = "0123456789abcdef";
                if (note.n_descsz * 2 != sizeof(kExpectedBuildId) - 1) return false;
                char actual[sizeof(kExpectedBuildId)]{};
                for (std::size_t j = 0; j < note.n_descsz; ++j) {
                    actual[j * 2] = hex[desc[j] >> 4];
                    actual[j * 2 + 1] = hex[desc[j] & 0x0f];
                }
                return std::strcmp(actual, kExpectedBuildId) == 0;
            }
            cursor += name_size + desc_size;
        }
    }
    return false;
}

int find_engine_callback(dl_phdr_info* info, std::size_t, void* opaque) {
    if (info->dlpi_name == nullptr || std::strstr(info->dlpi_name, kEngineSoname) == nullptr)
        return 0;
    if (!has_expected_build_id(info)) return 0;
    std::size_t end = 0;
    for (ElfW(Half) i = 0; i < info->dlpi_phnum; ++i) {
        const auto& ph = info->dlpi_phdr[i];
        if (ph.p_type == PT_LOAD && ph.p_vaddr <= std::numeric_limits<std::size_t>::max() - ph.p_memsz)
            end = std::max(end, static_cast<std::size_t>(ph.p_vaddr + ph.p_memsz));
    }
    if (end < apkde::ns_memory::kRequiredImageBytes) return 0;
    auto* image = static_cast<EngineImage*>(opaque);
    image->base = static_cast<std::uintptr_t>(info->dlpi_addr);
    image->size = end;
    image->headers = info->dlpi_phdr;
    image->header_count = info->dlpi_phnum;
    return 1;
}

bool segment_contains(const EngineImage& image, std::size_t offset, std::size_t length, ElfW(Word) flags) {
    if (offset > image.size || length > image.size - offset) return false;
    for (ElfW(Half) i = 0; i < image.header_count; ++i) {
        const auto& ph = image.headers[i];
        if (ph.p_type != PT_LOAD || (ph.p_flags & flags) != flags) continue;
        if (offset >= ph.p_vaddr && offset - ph.p_vaddr <= ph.p_memsz &&
            length <= ph.p_memsz - (offset - ph.p_vaddr)) return true;
    }
    return false;
}

bool locate_engine(EngineImage* image) {
    if (image == nullptr) return false;
    *image = EngineImage{};
    dl_iterate_phdr(find_engine_callback, image);
    return image->base != 0 && image->size >= apkde::ns_memory::kRequiredImageBytes;
}

bool read_engine_snapshot(const EngineImage& image, Snapshot* snapshot) {
    using namespace apkde::ns_memory;
    if (!segment_contains(image, kLayoutSentinelOffset, sizeof(std::uint64_t), PF_R) ||
        !segment_contains(image, kWorldLimitOffset, sizeof(std::uint64_t), PF_R) ||
        !segment_contains(image, kWorldAuxOffset, sizeof(std::uint64_t), PF_R) ||
        !segment_contains(image, kGraphicsLimitOffset, sizeof(std::uint64_t), PF_R) ||
        !segment_contains(image, kGraphicsAuxOffset, sizeof(std::uint64_t), PF_R)) return false;
    return read_snapshot(reinterpret_cast<const void*>(image.base), image.size, image.base, snapshot);
}
}  // namespace

extern "C" JNIEXPORT jboolean JNICALL
Java_com_thegwchr_fuzzy_NSMemory_read(JNIEnv* env, jclass, jlongArray output) {
    if (output == nullptr || env->GetArrayLength(output) < 4) return JNI_FALSE;
    EngineImage image;
    Snapshot snapshot{};
    if (!locate_engine(&image) || !read_engine_snapshot(image, &snapshot)) return JNI_FALSE;
    const jlong values[4] = {
        static_cast<jlong>(snapshot.world_limit),
        static_cast<jlong>(snapshot.world_aux),
        static_cast<jlong>(snapshot.graphics_limit),
        static_cast<jlong>(snapshot.graphics_aux),
    };
    env->SetLongArrayRegion(output, 0, 4, values);
    return env->ExceptionCheck() ? JNI_FALSE : JNI_TRUE;
}

extern "C" JNIEXPORT void JNICALL
Java_com_thegwchr_fuzzy_NSMemory_limit(JNIEnv*, jclass, jlong world_limit, jlong graphics_limit) {
    if (world_limit <= 0 || graphics_limit <= 0) return;
    EngineImage image;
    if (!locate_engine(&image)) return;
    using namespace apkde::ns_memory;
    if (!segment_contains(image, kLayoutSentinelOffset, sizeof(std::uint64_t), PF_R) ||
        !segment_contains(image, kWorldLimitOffset, sizeof(std::uint64_t), PF_R | PF_W) ||
        !segment_contains(image, kGraphicsLimitOffset, sizeof(std::uint64_t), PF_R | PF_W)) return;
    update_limits(reinterpret_cast<void*>(image.base), image.size, image.base,
                  static_cast<std::uint64_t>(world_limit), static_cast<std::uint64_t>(graphics_limit));
}

extern "C" JNIEXPORT void JNICALL
Java_com_thegwchr_fuzzy_NSMemory_purge(JNIEnv*, jclass) {
    // Numeric mallopt operations are observed; semantic names are not yet proven.
    if (mallopt(kObservedMalloptPrimary, 0) == 0)
        mallopt(kObservedMalloptFallback, 0);
}
