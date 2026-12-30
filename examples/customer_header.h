#define RCC_BASE 0x40023800U
#define RCC_AHB1ENR_OFFSET 0x30U
#define RCC_AHB1ENR_GPIOAEN (1U << 1U)

#define GPIOA_BASE 0x40020000U
#define GPIOA_BSRR_OFFSET 0x1CU
#define GPIOA_BSRR_BS5_Pos 4U
#define GPIOA_BSRR_BS5_Msk (0x1UL << GPIOA_BSRR_BS5_Pos)
#define GPIOA_ODR (*(volatile uint32_t *)(GPIOA_BASE + 0x14U))
#define GPIOA_BOGUS_REG (*(volatile uint32_t *)(GPIOA_BASE + 0x20U))

#define EXTI_PR_PR0 (1U << 0U)
