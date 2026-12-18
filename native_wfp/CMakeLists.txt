cmake_minimum_required(VERSION 3.16)
project(fixmate_wfp LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

add_library(fixmate_wfp SHARED
    fixmate_wfp.cpp
    fixmate_wfp.h
)

target_compile_definitions(fixmate_wfp PRIVATE FIXMATE_WFP_EXPORTS UNICODE _UNICODE)

if(WIN32)
    target_link_libraries(fixmate_wfp PRIVATE fwpuclnt rpcrt4 ws2_32 advapi32)
endif()
