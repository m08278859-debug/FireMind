cmake_minimum_required(VERSION 3.22.1)
project(firemind_native LANGUAGES C CXX)

set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)

# Local image-generation engine (CPU-only arm64).
set(SD_BUILD_SHARED_LIBS ON CACHE BOOL "" FORCE)
set(SD_BUILD_SHARED_GGML_LIB OFF CACHE BOOL "" FORCE)
set(SD_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(SD_BUILD_PCH OFF CACHE BOOL "" FORCE)
set(SD_OPENSSL OFF CACHE BOOL "" FORCE)
set(SD_WEBP OFF CACHE BOOL "" FORCE)
set(SD_WEBM OFF CACHE BOOL "" FORCE)
set(SD_OPENCL OFF CACHE BOOL "" FORCE)
set(SD_VULKAN OFF CACHE BOOL "" FORCE)
set(SD_METAL OFF CACHE BOOL "" FORCE)
set(SD_CUDA OFF CACHE BOOL "" FORCE)
set(SD_HIPBLAS OFF CACHE BOOL "" FORCE)
set(SD_MUSA OFF CACHE BOOL "" FORCE)
set(SD_SYCL OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)

set(SD_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}/vendor/stable-diffusion.cpp")
if(NOT EXISTS "${SD_SOURCE_DIR}/CMakeLists.txt")
    message(FATAL_ERROR "stable-diffusion.cpp source is missing.")
endif()

add_compile_options(-O3 -DNDEBUG)
add_subdirectory("${SD_SOURCE_DIR}" stable_diffusion_build)

# Separate text-to-motion model runtime. The Apache-2.0 C11 runtime has no third-party dependencies.
set(SM_SOURCE_DIR "${CMAKE_CURRENT_LIST_DIR}/vendor/sprongmotion-runtime")
if(NOT EXISTS "${SM_SOURCE_DIR}/include/sprongmotion.h")
    message(FATAL_ERROR "SprongMotion runtime source is missing.")
endif()
file(GLOB SM_SOURCES CONFIGURE_DEPENDS "${SM_SOURCE_DIR}/src/*.c")
if(NOT SM_SOURCES)
    message(FATAL_ERROR "No SprongMotion C sources were found.")
endif()
find_package(Threads REQUIRED)
add_library(sprongmotion STATIC ${SM_SOURCES})
target_include_directories(sprongmotion PUBLIC "${SM_SOURCE_DIR}/include")
target_compile_features(sprongmotion PUBLIC c_std_11)
target_compile_options(sprongmotion PRIVATE -O3 -ffp-contract=off -pthread)
set_target_properties(sprongmotion PROPERTIES POSITION_INDEPENDENT_CODE ON)
target_link_libraries(sprongmotion PUBLIC m Threads::Threads)

add_library(firemind_sd_jni SHARED firemind_sd_jni.cpp)
target_include_directories(firemind_sd_jni PRIVATE
    "${SD_SOURCE_DIR}/include"
    "${SM_SOURCE_DIR}/include"
)
find_library(android-log-lib log REQUIRED)
target_link_libraries(firemind_sd_jni PRIVATE stable-diffusion sprongmotion ${android-log-lib} m Threads::Threads)
target_compile_options(firemind_sd_jni PRIVATE -O3 -DNDEBUG)
