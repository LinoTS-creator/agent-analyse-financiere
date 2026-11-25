"""Boucle de correction (étape 2).

Les agents IA PROPOSENT des opérations ; le code Python de ce paquet les
valide (schéma, garde-fous G1 à G9), les applique sur une COPIE de la balance
et fait recontrôler la copie par l'étape 1. Python seul décide.

Le SDK anthropic ne sera importé que dans un module de ce paquet (lot 5) ;
les lots 1 à 4 n'ont aucune dépendance externe.
"""
