#include "reg_map.h"

/* Clock gate */

void pa5_set(void) {
  GPIOA->BSRR = GPIOA_BSRR_BS5_MSK;
}

/* W1C */

void exti_clear_line0(void) {
  EXTI->PR |= EXTI_PR_PR0_MSK;
}

int main(void) {
  pa5_set();
  exti_clear_line0();
  return 0;
}
