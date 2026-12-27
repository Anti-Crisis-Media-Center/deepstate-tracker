"""Службове 27.12: перевірка fb_balance після виправлення сторінок. Лише друкує."""
import analytics as A, fb_balance as B
for l in B.lines(A, A.YELLOW_PAGE_ID, A.fmt): print(l)
