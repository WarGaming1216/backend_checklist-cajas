import bcrypt


def hashear_secreto(secreto_plano: str) -> str:
    """Genera un hash bcrypt seguro (sirve para contraseña o PIN)."""
    if not secreto_plano:
        raise ValueError("La contraseña o PIN no puede estar vacío.")
    secreto_bytes = secreto_plano.encode("utf-8")
    salt = bcrypt.gensalt(rounds=12)
    hash_bytes = bcrypt.hashpw(secreto_bytes, salt)
    return hash_bytes.decode("utf-8")


def verificar_secreto(secreto_plano: str, hash_guardado: str) -> bool:
    """Compara un texto plano contra el hash almacenado en BD."""
    if not secreto_plano or not hash_guardado:
        return False
    try:
        return bcrypt.checkpw(
            secreto_plano.encode("utf-8"),
            hash_guardado.encode("utf-8"),
        )
    except ValueError:
        return False
