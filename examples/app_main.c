void pa5_set(void);
void exti_clear_line0(void);

/* Entry */

int main(void) {
  pa5_set();
  exti_clear_line0();
  return 0;
}
