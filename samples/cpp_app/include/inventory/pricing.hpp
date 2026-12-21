#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace inventory {

struct LineItem {
  std::int64_t unit_price_cents;
  std::int32_t quantity;
};

// Price after a percentage discount. The discount is rounded half up to a whole cent.
// Throws std::invalid_argument for a negative price or a percent outside [0, 100],
// and std::overflow_error for prices too large to compute safely.
std::int64_t apply_discount_cents(std::int64_t price_cents, int percent);

// Sum of unit_price * quantity over all items.
// Throws std::invalid_argument for negative values and std::overflow_error if the total does not fit.
std::int64_t order_total_cents(const std::vector<LineItem>& items);

// 1999 -> "$19.99". Throws std::invalid_argument for negative amounts.
std::string format_cents(std::int64_t cents);

}  // namespace inventory
