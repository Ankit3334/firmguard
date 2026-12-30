#include "reg_map.h"

/* W1C */

void exti_clear_line0(void) {
  EXTI->PR = EXTI_PR_PR0_MSK;
}
