cmake_minimum_required(VERSION 3.22.1)
project(apkde_native_reconstruction LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# ABI declarations only; no placeholder engine handlers are linked.
add_library(gtav_jni_abi_contract OBJECT tests/gtav_jni_abi_test.cpp)
target_include_directories(gtav_jni_abi_contract PRIVATE include)
target_compile_options(gtav_jni_abi_contract PRIVATE -Wall -Wextra -Werror)


# High-confidence reconstructed no-op JNI handlers; deliberately not linked into the game APK.
add_library(gtav_jni_reconstructed_handlers OBJECT reconstructed/GTAVNativeActivityNoopHandlers.cpp)
target_include_directories(gtav_jni_reconstructed_handlers PRIVATE include)
target_compile_options(gtav_jni_reconstructed_handlers PRIVATE -Wall -Wextra -Werror)
