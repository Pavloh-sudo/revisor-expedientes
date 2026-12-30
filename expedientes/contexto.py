from ia import obtener_motor


def motor(_request):
    return {"motor_ia": obtener_motor().modelo}
