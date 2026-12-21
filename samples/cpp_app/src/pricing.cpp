#include "inventory/pricing.hpp"

#include <limits>
#include <stdexcept>

namespace inventory {

namespace {
constexpr std::int64_t kInt64Max = std::numeric_limits<std::int64_t>::max();
}  // namespace

std::int64_t apply_discount_cents(std::int64_t price_cents, int percent) {
  if (price_cents < 0) {
    throw std::invalid_argument("price must not be negative");
  }
  if (percent < 0 || percent > 100) {
    throw std::invalid_argument("percent must be between 0 and 100");
  }
  // Keep price * percent + 50 inside int64.
  if (price_cents > kInt64Max / 100 - 1) {
    throw std::overflow_error("price is too large to discount safely");
  }
  const std::int64_t discount = (price_cents * percent + 50) / 100;
  return price_cents - discount;
}

std::int64_t order_total_cents(const std::vector<LineItem>& items) {
  std::int64_t total = 0;
  for (const LineItem& item : items) {
    if (item.unit_price_cents < 0 || item.quantity < 0) {
      throw std::invalid_argument("price and quantity must not be negative");
    }
    const std::int64_t quantity = item.quantity;
    if (quantity != 0 && item.unit_price_cents > kInt64Max / quantity) {
      throw std::overflow_error("line total overflows");
    }
    const std::int64_t line = item.unit_price_cents * quantity;
    if (total > kInt64Max - line) {
      throw std::overflow_error("order total overflows");
    }
    total += line;
  }
  return total;
}

std::string format_cents(std::int64_t cents) {
  if (cents < 0) {
    throw std::invalid_argument("amount must not be negative");
  }
  const std::int64_t dollars = cents / 100;
  const std::int64_t remainder = cents % 100;
  return "$" + std::to_string(dollars) + "." + (remainder < 10 ? "0" : "") + std::to_string(remainder);
}

}  // namespace inventory
