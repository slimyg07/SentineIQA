// INTENTIONALLY BROKEN tests used to demonstrate SentinelQA's failure analysis on C++.
// Only built with -DSENTINELQA_DEMO_FAILURES=ON; never part of the default (green) build.
#include <chrono>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <string>
#include <thread>

#include "inventory/pricing.hpp"
#include "test_support.hpp"

namespace {

// Wrong on purpose: 10% off 10000 is 9000, not 9500.
void assertion_mismatch() { EXPECT_EQ(inventory::apply_discount_cents(10000, 10), 9500); }

extern "C" void crash_logger(int) {
  // Typical of real crash handlers: say what happened, then die for real.
  std::fputs("Fatal error: SIGSEGV (segmentation fault / access violation)\n", stderr);
  std::fflush(stderr);
#ifdef _WIN32
  std::_Exit(139);  // avoid Windows error-reporting dialogs on headless CI
#else
  std::signal(SIGSEGV, SIG_DFL);
  std::raise(SIGSEGV);  // terminate by the real signal so CTest sees a crash
#endif
}

void null_deref_crash() {
  std::cout << "loading config...\n" << std::flush;
  std::signal(SIGSEGV, crash_logger);
  volatile int* pointer = nullptr;
  *pointer = 42;  // undefined behaviour: crashes the process
}

void hangs_forever() {
  std::cout << "waiting for worker pool (timeout configured in CTest)...\n" << std::flush;
  std::this_thread::sleep_for(std::chrono::seconds(30));  // CTest kills this test after 2 seconds
}

}  // namespace

int main(int argc, char** argv) {
  if (argc != 2) {
    std::cerr << "usage: demo_failures <assertion_mismatch|null_deref_crash|hangs_forever>\n";
    return 2;
  }
  const std::string name = argv[1];
  try {
    if (name == "assertion_mismatch") {
      assertion_mismatch();
    } else if (name == "null_deref_crash") {
      null_deref_crash();
    } else if (name == "hangs_forever") {
      hangs_forever();
    } else {
      std::cerr << "unknown demo test: " << name << "\n";
      return 2;
    }
  } catch (const testing_support::TestFailure& failure) {
    std::cout << failure.what() << "\n[  FAILED  ] " << name << "\n";
    return 1;
  }
  std::cout << "[  PASSED  ] " << name << "\n";
  return 0;
}
