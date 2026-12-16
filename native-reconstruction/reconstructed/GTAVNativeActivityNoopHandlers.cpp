#include "gtav_jni_contract.hpp"

// Reconstructed from Ghidra pseudocode for the exact Build ID-matched e161/e173
// payloads. Both original functions are four-byte return-only bodies.
// These definitions are not linked into the shipping APK.

extern "C" {

JNIEXPORT void JNICALL
Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetDisplayRefreshRate(
    JNIEnv* env, jclass clazz, jfloat refresh_rate) {
    (void)env;
    (void)clazz;
    (void)refresh_rate;
}

JNIEXPORT void JNICALL
Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetTextInputVisible(
    JNIEnv* env, jclass clazz, jboolean visible) {
    (void)env;
    (void)clazz;
    (void)visible;
}

}  // extern "C"
