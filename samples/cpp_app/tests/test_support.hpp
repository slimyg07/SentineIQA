// Minimal assertion helpers (no third-party framework, so CI needs no network fetch).
// Failure output deliberately mirrors GoogleTest's format, which SentinelQA's rules recognise.
#pragma once

#include <sstream>
#include <stdexcept>
#include <string>

namespace testing_support {

struct TestFailure : std::runtime_error {
  using std::runtime_error::runtime_error;
};

template <typename T>
std::string show(const T& value) {
  std::ostringstream out;
  out << value;
  return out.str();
}

inline std::string show(const std::string& value) { return "\"" + value + "\""; }

template <typename A, typename B>
void expect_eq(const A& actual, const B& expected, const char* actual_expr, const char* expected_expr,
               const char* file, int line) {
  if (!(actual == expected)) {
    std::ostringstream message;
    message << file << ":" << line << ": Failure\n"
            << "Expected equality of these values:\n"
            << "  " << actual_expr << "\n    Which is: " << show(actual) << "\n"
            << "  " << expected_expr << "\n    Which is: " << show(expected);
    throw TestFailure(message.str());
  }
}

}  // namespace testing_support

#define EXPECT_EQ(actual, expected) \
  ::testing_support::expect_eq((actual), (expected), #actual, #expected, __FILE__, __LINE__)

#define EXPECT_THROW(expression, exception_type)                                                    \
  do {                                                                                              \
    bool caught_expected = false;                                                                   \
    try {                                                                                           \
      (void)(expression);                                                                           \
    } catch (const exception_type&) {                                                               \
      caught_expected = true;                                                                       \
    } catch (...) {                                                                                 \
    }                                                                                               \
    if (!caught_expected) {                                                                         \
      throw ::testing_support::TestFailure(std::string(__FILE__) + ":" + std::to_string(__LINE__) + \
                                           ": Failure\nExpected: " #expression                      \
                                           " throws an exception of type " #exception_type);        \
    }                                                                                               \
  } while (false)
