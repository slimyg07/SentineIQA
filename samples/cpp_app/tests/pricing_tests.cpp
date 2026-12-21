// Usage: pricing_tests <test_name> | --list      (CTest runs one test per process)
#include <cstdint>
#include <exception>
#include <iostream>
#include <limits>
#include <map>
#include <stdexcept>
#include <string>
#include <vector>

#include "inventory/pricing.hpp"
#include "test_support.hpp"

using inventory::LineItem;
using inventory::apply_discount_cents;
using inventory::format_cents;
using inventory::order_total_cents;

namespace {

constexpr std::int64_t kInt64Max = std::numeric_limits<std::int64_t>::max();

// --- apply_discount_cents ---------------------------------------------------------------
void apply_discount_basic() { EXPECT_EQ(apply_discount_cents(10000, 10), 9000); }
void apply_discount_zero_percent() { EXPECT_EQ(apply_discount_cents(123, 0), 123); }
void apply_discount_full() { EXPECT_EQ(apply_discount_cents(500, 100), 0); }
void apply_discount_rounds_half_up() {
  // 50% of 5 cents is 2.5, rounded half up to 3, leaving 2.
  EXPECT_EQ(apply_discount_cents(5, 50), 2);
}
void apply_discount_zero_price() { EXPECT_EQ(apply_discount_cents(0, 50), 0); }
void apply_discount_rejects_negative_percent() { EXPECT_THROW(apply_discount_cents(100, -1), std::invalid_argument); }
void apply_discount_rejects_percent_over_100() { EXPECT_THROW(apply_discount_cents(100, 101), std::invalid_argument); }
void apply_discount_rejects_negative_price() { EXPECT_THROW(apply_discount_cents(-1, 10), std::invalid_argument); }
void apply_discount_overflow_guard() { EXPECT_THROW(apply_discount_cents(kInt64Max, 10), std::overflow_error); }

// --- order_total_cents ------------------------------------------------------------------
void order_total_empty() { EXPECT_EQ(order_total_cents({}), 0); }
void order_total_basic() { EXPECT_EQ(order_total_cents({{1000, 2}, {250, 4}}), 3000); }
void order_total_zero_quantity() { EXPECT_EQ(order_total_cents({{999, 0}}), 0); }
void order_total_rejects_negative_quantity() { EXPECT_THROW(order_total_cents({{100, -1}}), std::invalid_argument); }
void order_total_overflow_in_line() { EXPECT_THROW(order_total_cents({{kInt64Max / 2, 3}}), std::overflow_error); }
void order_total_overflow_in_sum() { EXPECT_THROW(order_total_cents({{kInt64Max, 1}, {1, 1}}), std::overflow_error); }

// --- format_cents -----------------------------------------------------------------------
void format_cents_basic() { EXPECT_EQ(format_cents(1999), std::string("$19.99")); }
void format_cents_zero() { EXPECT_EQ(format_cents(0), std::string("$0.00")); }
void format_cents_pads_cents() { EXPECT_EQ(format_cents(5), std::string("$0.05")); }
void format_cents_rejects_negative() { EXPECT_THROW(format_cents(-1), std::invalid_argument); }

using TestFunction = void (*)();

const std::map<std::string, TestFunction>& registry() {
  static const std::map<std::string, TestFunction> tests = {
      {"apply_discount_basic", &apply_discount_basic},
      {"apply_discount_zero_percent", &apply_discount_zero_percent},
      {"apply_discount_full", &apply_discount_full},
      {"apply_discount_rounds_half_up", &apply_discount_rounds_half_up},
      {"apply_discount_zero_price", &apply_discount_zero_price},
      {"apply_discount_rejects_negative_percent", &apply_discount_rejects_negative_percent},
      {"apply_discount_rejects_percent_over_100", &apply_discount_rejects_percent_over_100},
      {"apply_discount_rejects_negative_price", &apply_discount_rejects_negative_price},
      {"apply_discount_overflow_guard", &apply_discount_overflow_guard},
      {"order_total_empty", &order_total_empty},
      {"order_total_basic", &order_total_basic},
      {"order_total_zero_quantity", &order_total_zero_quantity},
      {"order_total_rejects_negative_quantity", &order_total_rejects_negative_quantity},
      {"order_total_overflow_in_line", &order_total_overflow_in_line},
      {"order_total_overflow_in_sum", &order_total_overflow_in_sum},
      {"format_cents_basic", &format_cents_basic},
      {"format_cents_zero", &format_cents_zero},
      {"format_cents_pads_cents", &format_cents_pads_cents},
      {"format_cents_rejects_negative", &format_cents_rejects_negative},
  };
  return tests;
}

}  // namespace

int main(int argc, char** argv) {
  if (argc == 2 && std::string(argv[1]) == "--list") {
    for (const auto& entry : registry()) {
      std::cout << entry.first << "\n";
    }
    return 0;
  }
  if (argc != 2) {
    std::cerr << "usage: pricing_tests <test_name> | --list\n";
    return 2;
  }
  const std::string name = argv[1];
  const auto found = registry().find(name);
  if (found == registry().end()) {
    std::cerr << "unknown test: " << name << "\n";
    return 2;
  }
  try {
    found->second();
  } catch (const testing_support::TestFailure& failure) {
    std::cout << failure.what() << "\n[  FAILED  ] " << name << "\n";
    return 1;
  } catch (const std::exception& error) {
    std::cout << "unexpected exception: " << error.what() << "\n[  FAILED  ] " << name << "\n";
    return 1;
  }
  std::cout << "[  PASSED  ] " << name << "\n";
  return 0;
}
