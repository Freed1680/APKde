#include "gtav_jni_contract.hpp"

int main() {
    Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetDisplayRefreshRate(
        nullptr, nullptr, 60.0F);
    Java_com_thegwchr_fuzzy_GTAVNativeActivity_nativeSetTextInputVisible(
        nullptr, nullptr, JNI_TRUE);
    return 0;
}
