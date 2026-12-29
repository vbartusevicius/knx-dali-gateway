#include "device/OledPanel.hpp"

#include <array>
#include <cstddef>
#include <cstdint>

#include "device/OledDisplay.hpp"

namespace gateway::device {

std::array<std::uint8_t, 25> oled_panel_init(const OledLayoutStrategy& strategy) noexcept {
    return {
        0xAE,  // Display OFF
        0xD5,
        0x80,  // Set oscillator clock
        0xA8,
        strategy.ssd1306_mux_ratio(),  // Multiplex ratio
        0xD3,
        0x00,  // Display offset 0
        0x40,  // Start line 0
        0x8D,
        strategy.charge_pump_setting(),  // Enable internal charge pump
        0x20,
        0x02,                           // Page addressing: the only mode both controllers share
        0xA1,                           // Segment remap
        strategy.com_scan_direction(),  // COM scan direction
        0xDA,
        strategy.ssd1306_com_pins(),
        0x81,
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
    const bool portrait = display.height() > display.width();
    for (std::size_t column = 0; column < oled_panel_columns; ++column) {
        for (std::size_t bit = 0; bit < 8U; ++bit) {
            const std::size_t row = std::size_t{page} * 8U + bit;
            const std::size_t x = portrait ? row : column;
            const std::size_t y = portrait ? oled_panel_columns - 1U - column : row;
            if (display.pixel(static_cast<std::uint8_t>(x), static_cast<std::uint8_t>(y))) {
                bytes[column] |= static_cast<std::uint8_t>(1U << bit);
            }
        }
    }
    return bytes;
}

}  // namespace gateway::device
