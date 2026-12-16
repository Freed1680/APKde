#pragma once

#include <jni.h>

// Recovered from work/launcherV2/smali/com/thegwchr/fuzzy/GTAVNativeActivity.smali.
// ELF symbols and per-version addresses/sizes: ../engine-jni-map.tsv.
// All 18 methods are static Java natives, so JNI receives jclass.
// Declarations only: behavior remains UNKNOWN until reviewed evidence supports it.

extern "C" {
JNIEXPORT jboolean JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeWantsPointerCapture(JNIEnv*, jclass);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeBackKey(JNIEnv*, jclass, jboolean);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetRefreshRates(JNIEnv*, jclass, jfloatArray);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetDisplayRefreshRate(JNIEnv*, jclass, jfloat);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSubmitTextInputResult(JNIEnv*, jclass, jint, jstring, jboolean);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetTextInputVisible(JNIEnv*, jclass, jboolean);
JNIEXPORT jint JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchDrawList(JNIEnv*, jclass, jfloatArray);
JNIEXPORT jint JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchPreview(JNIEnv*, jclass, jint, jfloatArray);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchGlyph(JNIEnv*, jclass, jint, jint, jint, jintArray);
JNIEXPORT jboolean JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchEditor(JNIEnv*, jclass, jint, jint, jint, jfloat, jfloat, jfloat);
JNIEXPORT jstring JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchHint(JNIEnv*, jclass, jint);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeTouchGyro(JNIEnv*, jclass, jfloat, jfloat, jboolean);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeJoinGamer(JNIEnv*, jclass, jlong);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeInviteGamer(JNIEnv*, jclass, jlong);
JNIEXPORT jboolean JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeInOnlineSession(JNIEnv*, jclass);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeOverlayClosed(JNIEnv*, jclass);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeBatteryStats(JNIEnv*, jclass, jfloat, jfloat, jboolean);
JNIEXPORT void JNICALL Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeCrashRelay(JNIEnv*, jclass, jint, jint);
}
