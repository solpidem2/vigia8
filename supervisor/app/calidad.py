"""Control de calidad de las descripciones del VLM.

Motivo: con modelos pequeños (SmolVLM-256M) la respuesta es un JSON válido pero
inútil — repite la clase del detector ("person"). Presentar eso como descripción
es engañoso, así que se marca con el aviso `descripcion_pobre` y la app puede
avisar en vez de fingir.
"""

from __future__ import annotations

MINIMO_CARACTERES = 15
MINIMO_PALABRAS = 4


def descripcion_util(descripcion: str, clase: str) -> bool:
    """True si la descripción aporta algo más que repetir la clase detectada."""
    texto = (descripcion or "").strip().lower()
    if len(texto) < MINIMO_CARACTERES:
        return False

    palabras = texto.split()
    if len(palabras) < MINIMO_PALABRAS:
        return False

    # "person", "persona", "person detected" ... repeticiones de la clase.
    clase_limpia = (clase or "").strip().lower()
    if clase_limpia and clase_limpia in palabras and len(palabras) <= 2:
        return False

    # Todo el texto son variantes de la clase.
    sin_puntuacion = texto.strip(" .,;:!")
    if clase_limpia and sin_puntuacion == clase_limpia:
        return False

    return True
