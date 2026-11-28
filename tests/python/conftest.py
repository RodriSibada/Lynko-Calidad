import os
import sys

BACKEND = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "Lynko", "Backend"))
# El backend usa rutas relativas (storage/, templates/); se ejecutan las pruebas desde su carpeta.
os.chdir(BACKEND)
sys.path.insert(0, BACKEND)
