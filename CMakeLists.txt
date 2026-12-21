cmake_minimum_required(VERSION 3.20)
project(VALHOLO CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
add_executable(valholo-native core/native/main.cpp)
target_include_directories(valholo-native PRIVATE core/native)
enable_testing()
add_test(NAME native_hologram_selfcheck COMMAND valholo-native 128)
# Android ARM64: configure with the NDK toolchain file, e.g.
#   cmake -DCMAKE_TOOLCHAIN_FILE=$NDK/build/cmake/android.toolchain.cmake \
#         -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-29 ..
