#include "reg_map.h"

/* Clock gate */

void pa5_set(void) {
  RCC->AHB1ENR |= RCC_AHB1ENR_GPIOAEN_MSK;
  GPIOA->BSRR = GPIOA_BSRR_BS5_MSK;
}
