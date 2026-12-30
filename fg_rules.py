# W1C / write semantics (SVD 1.3 does not encode these)

W1C = {
    ('EXTI', 'PR'),
}

# Clock enable gates (RM0090, STM32F4)

CLOCK_GATES = {
    'GPIOA': ('RCC', 'AHB1ENR', 0),
    'GPIOB': ('RCC', 'AHB1ENR', 1),
    'GPIOC': ('RCC', 'AHB1ENR', 2),
    'GPIOD': ('RCC', 'AHB1ENR', 3),
    'GPIOE': ('RCC', 'AHB1ENR', 4),
    'GPIOF': ('RCC', 'AHB1ENR', 5),
    'GPIOG': ('RCC', 'AHB1ENR', 6),
    'GPIOH': ('RCC', 'AHB1ENR', 7),
    'CRC': ('RCC', 'AHB1ENR', 12),
    'DMA1': ('RCC', 'AHB1ENR', 21),
    'DMA2': ('RCC', 'AHB1ENR', 22),
    'USART1': ('RCC', 'APB2ENR', 4),
    'USART2': ('RCC', 'APB1ENR', 17),
    'SPI1': ('RCC', 'APB2ENR', 12),
    'I2C1': ('RCC', 'APB1ENR', 21),
    'ADC1': ('RCC', 'APB2ENR', 8),
    'TIM2': ('RCC', 'APB1ENR', 0),
}


PRESETS = {
    'EXTI_PR': 0x00000005,
}


def is_w1c(per, reg):
    return (per, reg) in W1C


def clock_gate(per):
    return CLOCK_GATES.get(per)
