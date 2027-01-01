cmake_minimum_required(VERSION 3.22)
project(OpenGrandLV2 VERSION 0.5.0 LANGUAGES C CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
if(NOT CMAKE_BUILD_TYPE)
    set(CMAKE_BUILD_TYPE Release)
endif()
set(CMAKE_C_FLAGS_RELEASE "-O3 -DNDEBUG")
set(CMAKE_CXX_FLAGS_RELEASE "-O3 -DNDEBUG")
set(OPEN_GRAND_CPU native CACHE STRING "Value for -march/-mcpu")
if(CMAKE_SYSTEM_PROCESSOR MATCHES "aarch64")
    add_compile_options(-mcpu=${OPEN_GRAND_CPU})
else()
    add_compile_options(-march=${OPEN_GRAND_CPU})
endif()

find_package(Python3 REQUIRED COMPONENTS Interpreter)
set(V ${CMAKE_CURRENT_SOURCE_DIR}/vendor/open_grand)
set(LUNE ${CMAKE_CURRENT_BINARY_DIR}/gen/Lune.inc)
file(GLOB_RECURSE solver CONFIGURE_DEPENDS ${V}/src/audio/lune/*)
add_custom_command(OUTPUT ${LUNE}
    COMMAND Python3::Interpreter ${CMAKE_CURRENT_SOURCE_DIR}/tools/gen.py ${LUNE}
    DEPENDS tools/gen.py ${V}/plugin/adapt.py ${solver} VERBATIM)
add_custom_target(lune DEPENDS ${LUNE})
include_directories(src ${CMAKE_CURRENT_BINARY_DIR}/gen)

set(BUNDLE ${CMAKE_CURRENT_BINARY_DIR}/open-grand.lv2)
add_library(open_grand MODULE src/open_grand.cpp)
add_dependencies(open_grand lune)
set_target_properties(open_grand PROPERTIES PREFIX "" CXX_VISIBILITY_PRESET hidden
    LIBRARY_OUTPUT_DIRECTORY ${BUNDLE})
set(WIDGET ${CMAKE_CURRENT_SOURCE_DIR}/zyngui/zynthian_widget_open_grand.py
    ${CMAKE_CURRENT_SOURCE_DIR}/zyngui/zynthian_widget_open_grand.html)
# Relink, and so copy the bundle files again, when only a description changes.
set_property(TARGET open_grand PROPERTY LINK_DEPENDS ${CMAKE_CURRENT_SOURCE_DIR}/src/manifest.ttl
    ${CMAKE_CURRENT_SOURCE_DIR}/src/open_grand.ttl ${CMAKE_CURRENT_SOURCE_DIR}/src/presets.ttl ${CMAKE_CURRENT_SOURCE_DIR}/src/lune.bin ${CMAKE_CURRENT_SOURCE_DIR}/src/CHANGES.txt ${WIDGET})
target_link_options(open_grand PRIVATE -Wl,--no-undefined)
add_custom_command(TARGET open_grand POST_BUILD
    COMMAND ${CMAKE_COMMAND} -E copy_if_different
        ${CMAKE_CURRENT_SOURCE_DIR}/src/manifest.ttl ${CMAKE_CURRENT_SOURCE_DIR}/src/open_grand.ttl
        ${CMAKE_CURRENT_SOURCE_DIR}/src/presets.ttl ${WIDGET} ${CMAKE_CURRENT_SOURCE_DIR}/src/lune.bin ${CMAKE_CURRENT_SOURCE_DIR}/src/CHANGES.txt ${V}/LICENSE ${V}/NOTICE.txt ${BUNDLE})

add_executable(parity ${V}/plugin/parity.cpp ${V}/plugin/reference.c)
add_executable(bench ${V}/plugin/bench.cpp)
add_dependencies(parity lune)
add_dependencies(bench lune)
add_executable(host test/host.cpp)
target_link_libraries(host PRIVATE ${CMAKE_DL_LIBS})

enable_testing()
add_test(NAME parity COMMAND parity ${V}/src/audio/lune.bin)
add_test(NAME plugin COMMAND host ${BUNDLE} test)
