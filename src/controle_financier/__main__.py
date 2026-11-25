"""Permet de lancer : python -m controle_financier balance.csv -o resultat.json"""

import sys

from controle_financier.sortie import main

sys.exit(main())
