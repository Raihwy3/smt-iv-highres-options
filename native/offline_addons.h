#ifndef SMT_OFFLINE_ADDONS_H
#define SMT_OFFLINE_ADDONS_H
#include <stdbool.h>
void smt_addons_begin(void);
bool smt_addons_update(void);
void smt_addons_draw(int x,int y);
void smt_addons_draw_top(void);
#endif
