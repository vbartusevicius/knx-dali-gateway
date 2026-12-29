#include "device/OledPanel.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

#include "device/OledDisplay.hpp"

namespace gateway::device {

std::array<std::uint8_t, 25> oled_panel_init() noexcept {
    return {
        0xAE,  // Display OFF
        0xD5,
        0x80,  // Set oscillator clock
        0xA8,
        0x3F,  // Multiplex ratio
        0xD3,
        0x00,  // Display offset 0
        0x40,  // Start line 0
        0x8D,
        // SSD1312 rev 1.0: its enable bit differs from the SSD1306's, whose 14h leaves the pump off. 12h
        // = 7.5 V, at which the 470k IREF resistor gives 11.7 uA (datasheet: 10 +- 2 uA).
        0x12, 0x20,
        0x02,  // Page addressing
        0xA1,  // Segment remap
        // With segment remap A1h this panel needs the normal scan: C8h, right for the SSD1306, mirrors the
        // picture.
        0xC0, 0xDA, 0x12, 0x81,
        0xCF,  // COM pins + contrast
        0xD9,
        0xF1,  // Pre-charge period
        0xDB,
        0x40,  // VCOMH deselect level
        0xA4,  // Entire display ON from RAM
        0xA6,  // Normal (non-inverted) display
        0xAF   // Display ON
    };
}

std::array<std::uint8_t, 3> oled_panel_page_address(std::uint8_t page) noexcept {
    return {static_cast<std::uint8_t>(0xB0U | (page & 0x07U)), 0x00U, 0x10U};
}

OledPanelPage oled_panel_page(const OledDisplay& display, std::uint8_t page) noexcept {
    OledPanelPage bytes{};
    for (std::size_t column = 0; column < oled_panel_columns; ++column) {
        for (std::size_t bit = 0; bit < 8U; ++bit) {
            const std::size_t row = std::size_t{page} * 8U + bit;
            const std::size_t y = oled_panel_columns - 1U - column;
            if (display.pixel(static_cast<std::uint8_t>(row), static_cast<std::uint8_t>(y))) {
                bytes[column] |= static_cast<std::uint8_t>(1U << bit);
            }
        }
    }
    return bytes;
}

}  // namespace gateway::device
