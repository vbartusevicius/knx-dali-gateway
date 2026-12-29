#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

#include "device/OledDisplay.hpp"

namespace gateway::device {

// Controller side of the display: the SSD1312 drives 128 columns x 8 pages
// although the panel is mounted upright.
inline constexpr std::size_t oled_panel_columns = 128;
inline constexpr std::size_t oled_panel_pages = 8;

using OledPanelPage = std::array<std::uint8_t, oled_panel_columns>;

[[nodiscard]] std::array<std::uint8_t, 25> oled_panel_init() noexcept;

// Selects a page and its first column.
[[nodiscard]] std::array<std::uint8_t, 3> oled_panel_page_address(std::uint8_t page) noexcept;

// One page of the portrait canvas as the controller stores it: turned 90 degrees.
[[nodiscard]] OledPanelPage oled_panel_page(const OledDisplay& display, std::uint8_t page) noexcept;

}  // namespace gateway::device
