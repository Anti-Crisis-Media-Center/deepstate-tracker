"""18.12.2026: службова – аналіз двох статей у журнал (DRY_RUN), видалити після."""
import os, subprocess, sys
for p in ["/pidpryyemczi-kramatorska-rozpovily-pro-vyklyky-vijny-ta-bachennya-majbutnogo-mista/",
          "/zhinky-z-donechchyny-za-kordonom-chomu-ne-pospishayut-povernutysya-dodomu/"]:
    print("=====", p, flush=True)
    subprocess.run([sys.executable, "article.py"], env={**os.environ, "ARTICLE_PATH": p, "DRY_RUN": "1"})
