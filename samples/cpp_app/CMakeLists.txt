cmake_minimum_required(VERSION 3.21)  # 3.21 added `ctest --output-junit`
project(SentinelQASampleCpp VERSION 0.1.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(SENTINELQA_BUILD_TESTS "Build the CTest test executables" ON)
option(SENTINELQA_DEMO_FAILURES
       "Also build INTENTIONALLY FAILING demo tests (assertion, crash, timeout) for SentinelQA to analyse" OFF)

# Warnings on, but never -Werror: a new compiler release must not break the build.
function(sentinelqa_warnings target)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4 /permissive-)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
  endif()
endfunction()

add_library(pricing STATIC src/pricing.cpp)
target_include_directories(pricing PUBLIC include)
sentinelqa_warnings(pricing)

if(SENTINELQA_BUILD_TESTS)
  enable_testing()

  add_executable(pricing_tests tests/pricing_tests.cpp)
  target_include_directories(pricing_tests PRIVATE tests)
  target_link_libraries(pricing_tests PRIVATE pricing)
  sentinelqa_warnings(pricing_tests)

  # One CTest entry per test function, so JUnit reports have per-test granularity.
  # Keep this list in sync with the registry in tests/pricing_tests.cpp (the `--list` flag prints it).
  set(PRICING_TESTS
    apply_discount_basic
    apply_discount_zero_percent
    apply_discount_full
    apply_discount_rounds_half_up
    apply_discount_zero_price
    apply_discount_rejects_negative_percent
    apply_discount_rejects_percent_over_100
    apply_discount_rejects_negative_price
    apply_discount_overflow_guard
    order_total_empty
    order_total_basic
    order_total_zero_quantity
    order_total_rejects_negative_quantity
    order_total_overflow_in_line
    order_total_overflow_in_sum
    format_cents_basic
    format_cents_zero
    format_cents_pads_cents
    format_cents_rejects_negative)
  foreach(test_name IN LISTS PRICING_TESTS)
    add_test(NAME pricing.${test_name} COMMAND pricing_tests ${test_name})
    set_tests_properties(pricing.${test_name} PROPERTIES TIMEOUT 30)
  endforeach()

  if(SENTINELQA_DEMO_FAILURES)
    add_executable(demo_failures tests/demo_failures.cpp)
    target_include_directories(demo_failures PRIVATE tests)
    target_link_libraries(demo_failures PRIVATE pricing)
    sentinelqa_warnings(demo_failures)

    foreach(test_name assertion_mismatch null_deref_crash hangs_forever)
      add_test(NAME demo.${test_name} COMMAND demo_failures ${test_name})
    endforeach()
    set_tests_properties(demo.assertion_mismatch demo.null_deref_crash PROPERTIES TIMEOUT 30)
    set_tests_properties(demo.hangs_forever PROPERTIES TIMEOUT 2)  # CTest kills it after 2s -> a Timeout failure
  endif()
endif()
