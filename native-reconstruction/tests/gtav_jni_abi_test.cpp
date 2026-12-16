#include "gtav_jni_contract.hpp"
#include <type_traits>

using Bool0 = jboolean (JNICALL *)(JNIEnv*, jclass);
using VoidBool = void (JNICALL *)(JNIEnv*, jclass, jboolean);
using VoidFloatArray = void (JNICALL *)(JNIEnv*, jclass, jfloatArray);
using VoidFloat = void (JNICALL *)(JNIEnv*, jclass, jfloat);
using VoidIntStringBool = void (JNICALL *)(JNIEnv*, jclass, jint, jstring, jboolean);
using IntFloatArray = jint (JNICALL *)(JNIEnv*, jclass, jfloatArray);
using IntIntFloatArray = jint (JNICALL *)(JNIEnv*, jclass, jint, jfloatArray);
using Void3IntIntArray = void (JNICALL *)(JNIEnv*, jclass, jint, jint, jint, jintArray);
using Bool3Int3Float = jboolean (JNICALL *)(JNIEnv*, jclass, jint, jint, jint, jfloat, jfloat, jfloat);
using StringInt = jstring (JNICALL *)(JNIEnv*, jclass, jint);
using Void2FloatBool = void (JNICALL *)(JNIEnv*, jclass, jfloat, jfloat, jboolean);
using VoidLong = void (JNICALL *)(JNIEnv*, jclass, jlong);
using Void2Int = void (JNICALL *)(JNIEnv*, jclass, jint, jint);

static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeWantsPointerCapture), Bool0>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeBackKey), VoidBool>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetRefreshRates), VoidFloatArray>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetDisplayRefreshRate), VoidFloat>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSubmitTextInputResult), VoidIntStringBool>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetTextInputVisible), VoidBool>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchDrawList), IntFloatArray>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchPreview), IntIntFloatArray>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchGlyph), Void3IntIntArray>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchEditor), Bool3Int3Float>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchHint), StringInt>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchGyro), Void2FloatBool>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeJoinGamer), VoidLong>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeInviteGamer), VoidLong>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeInOnlineSession), Bool0>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeOverlayClosed), void (JNICALL *)(JNIEnv*, jclass)>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeBatteryStats), Void2FloatBool>);
static_assert(std::is_same_v<decltype(&Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeCrashRelay), Void2Int>);

int main() { return 0; }
