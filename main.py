import os
import re
import secrets
from datetime import datetime
from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

import models
from database import engine, get_db, SessionLocal

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Sistema Odontológico")

SECRET_KEY = os.getenv("SECRET_KEY", "cambia-esta-clave-por-una-segura-2026")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY)

ADMIN_USER = os.getenv("ADMIN_USER", "admin")
ADMIN_PASS = os.getenv("ADMIN_PASS", "admin123")
USER_USER = os.getenv("USER_USER", "recepcion")
USER_PASS = os.getenv("USER_PASS", "recepcion123")

templates = Jinja2Templates(directory="templates")

DIENTES_SUPERIORES = [18, 17, 16, 15, 14, 13, 12, 11, 21, 22, 23, 24, 25, 26, 27, 28]
DIENTES_INFERIORES = [48, 47, 46, 45, 44, 43, 42, 41, 31, 32, 33, 34, 35, 36, 37, 38]

ESTADOS_COLORES = {
    "Sano": "bg-white text-slate-800 border-slate-300",
    "Caries": "bg-red-100 text-red-900 border-red-500",
    "Resina": "bg-blue-100 text-blue-900 border-blue-500",
    "Corona": "bg-amber-100 text-amber-900 border-amber-500",
    "Endodoncia": "bg-purple-100 text-purple-900 border-purple-500",
    "Extraccion": "bg-orange-100 text-orange-900 border-orange-500",
    "Ausente": "bg-slate-300 text-slate-600 border-slate-500 line-through",
    "Implante": "bg-emerald-100 text-emerald-900 border-emerald-600",
}


def normalizar_cedula(cedula: str) -> str:
    """Quita espacios, guiones y cualquier carácter que no sea número o letra."""
    return re.sub(r"[^0-9a-zA-Z]", "", cedula or "").upper()


def inicializar_usuarios():
    db = SessionLocal()
    try:
        if not db.query(models.Usuario).filter(models.Usuario.username == ADMIN_USER).first():
            db.add(models.Usuario(username=ADMIN_USER, password=ADMIN_PASS, rol="admin"))
        if not db.query(models.Usuario).filter(models.Usuario.username == USER_USER).first():
            db.add(models.Usuario(username=USER_USER, password=USER_PASS, rol="usuario"))
        db.commit()
    finally:
        db.close()


inicializar_usuarios()


def obtener_usuario_actual(request: Request):
    return request.session.get("user")


# --- AUTENTICACIÓN Y CAMBIO DE CLAVE ---

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    if obtener_usuario_actual(request):
        return RedirectResponse(url="/", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": None},
    )


@app.post("/login")
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(models.Usuario).filter(models.Usuario.username == username.strip()).first()
    if user and secrets.compare_digest(password, user.password):
        request.session["user"] = {"username": user.username, "rol": user.rol}
        return RedirectResponse(url="/", status_code=303)

    return templates.TemplateResponse(
        request=request,
        name="login.html",
        context={"error": "Usuario o contraseña incorrectos."},
        status_code=401,
    )


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/cambiar-clave", response_class=HTMLResponse)
def cambiar_clave_page(request: Request):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(
        request=request,
        name="cambiar_clave.html",
        context={"usuario": usuario, "error": None, "ok": None},
    )


@app.post("/cambiar-clave", response_class=HTMLResponse)
def cambiar_clave_submit(
    request: Request,
    clave_actual: str = Form(...),
    clave_nueva: str = Form(...),
    confirmar_clave: str = Form(...),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    user_db = db.query(models.Usuario).filter(models.Usuario.username == usuario["username"]).first()
    if not user_db or not secrets.compare_digest(clave_actual, user_db.password):
        return templates.TemplateResponse(
            request=request,
            name="cambiar_clave.html",
            context={"usuario": usuario, "error": "La clave actual es incorrecta.", "ok": None},
            status_code=400,
        )

    if clave_nueva != confirmar_clave:
        return templates.TemplateResponse(
            request=request,
            name="cambiar_clave.html",
            context={"usuario": usuario, "error": "Las claves nuevas no coinciden.", "ok": None},
            status_code=400,
        )

    user_db.password = clave_nueva
    db.commit()

    return templates.TemplateResponse(
        request=request,
        name="cambiar_clave.html",
        context={"usuario": usuario, "error": None, "ok": "Clave actualizada correctamente."},
    )


# --- RUTAS PRINCIPALES ---

@app.get("/", response_class=HTMLResponse)
def inicio(request: Request, q: str = "", msg: str = "", db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    query = db.query(models.Paciente)
    if q.strip():
        termino = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.Paciente.nombres.ilike(termino),
                models.Paciente.cedula.ilike(termino),
            )
        )
    pacientes = query.order_by(models.Paciente.id.desc()).all()
    todos_pacientes = db.query(models.Paciente).order_by(models.Paciente.nombres.asc()).all()
    todas_citas = db.query(models.Cita).order_by(models.Cita.fecha_hora.desc()).all()
    ahora = datetime.now()

    citas_activas = [c for c in todas_citas if c.estado == "Programada" and c.fecha_hora >= ahora]
    citas_historial = [c for c in todas_citas if c not in citas_activas]

    saldos = {}
    for p in pacientes:
        total = sum(c.valor for c in p.cargos)
        abono = sum(c.abono for c in p.cargos)
        saldos[p.id] = max(0.0, total - abono)

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "pacientes": pacientes,
            "todos_pacientes": todos_pacientes,
            "citas_activas": citas_activas,
            "citas_historial": citas_historial,
            "q": q,
            "msg": msg,
            "saldos": saldos,
            "ahora": ahora,
            "usuario": usuario,
        },
    )


@app.post("/pacientes")
def crear_paciente(
    request: Request,
    cedula: str = Form(...),
    nombres: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    alergias: str = Form("Ninguna"),
    enfermedades_base: str = Form("Ninguna"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    cedula_limpia = cedula.strip()
    cedula_norm = normalizar_cedula(cedula_limpia)

    pacientes_db = db.query(models.Paciente).all()
    if any(normalizar_cedula(p.cedula) == cedula_norm for p in pacientes_db):
        return RedirectResponse(url="/?msg=cedula_duplicada", status_code=303)

    nuevo = models.Paciente(
        cedula=cedula_limpia,
        nombres=nombres.strip(),
        telefono=telefono.strip(),
        email=email.strip(),
        alergias=alergias.strip() or "Ninguna",
        enfermedades_base=enfermedades_base.strip() or "Ninguna",
    )
    db.add(nuevo)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return RedirectResponse(url="/?msg=cedula_duplicada", status_code=303)

    return RedirectResponse(url="/?msg=paciente_creado", status_code=303)


@app.post("/pacientes/{paciente_id}/actualizar")
def actualizar_paciente(
    request: Request,
    paciente_id: int,
    cedula: str = Form(...),
    nombres: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    alergias: str = Form("Ninguna"),
    enfermedades_base: str = Form("Ninguna"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if not paciente:
        return RedirectResponse(url="/", status_code=303)

    cedula_limpia = cedula.strip()
    cedula_norm = normalizar_cedula(cedula_limpia)

    otros = db.query(models.Paciente).filter(models.Paciente.id != paciente_id).all()
    if any(normalizar_cedula(p.cedula) == cedula_norm for p in otros):
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cedula_duplicada", status_code=303)

    paciente.cedula = cedula_limpia
    paciente.nombres = nombres.strip()
    paciente.telefono = telefono.strip()
    paciente.email = email.strip()
    paciente.alergias = alergias.strip() or "Ninguna"
    paciente.enfermedades_base = enfermedades_base.strip() or "Ninguna"
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cedula_duplicada", status_code=303)

    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=paciente_actualizado", status_code=303)


@app.post("/pacientes/{paciente_id}/eliminar")
def eliminar_paciente(
    request: Request,
    paciente_id: int,
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario["rol"] != "admin":
        return RedirectResponse(url="/?msg=sin_permiso", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if paciente:
        db.query(models.Cita).filter(models.Cita.paciente_id == paciente_id).delete()
        db.query(models.OdontogramaRegistro).filter(models.OdontogramaRegistro.paciente_id == paciente_id).delete()
        db.query(models.Evolucion).filter(models.Evolucion.paciente_id == paciente_id).delete()
        db.query(models.Cargo).filter(models.Cargo.paciente_id == paciente_id).delete()
        db.delete(paciente)
        db.commit()
    return RedirectResponse(url="/?msg=paciente_eliminado", status_code=303)


@app.post("/citas")
def crear_cita(
    request: Request,
    paciente_id: int = Form(...),
    fecha_hora: str = Form(...),
    motivo: str = Form(...),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    dt = datetime.fromisoformat(fecha_hora)
    nueva_cita = models.Cita(
        paciente_id=paciente_id,
        fecha_hora=dt,
        motivo=motivo.strip(),
        estado="Programada",
    )
    db.add(nueva_cita)
    db.commit()
    return RedirectResponse(url="/?msg=cita_creada", status_code=303)


@app.post("/citas/{cita_id}/estado")
def actualizar_estado_cita(
    request: Request,
    cita_id: int,
    estado: str = Form(...),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    cita = db.query(models.Cita).filter(models.Cita.id == cita_id).first()
    if cita:
        cita.estado = estado
        db.commit()
    return RedirectResponse(url="/?msg=cita_actualizada", status_code=303)


@app.get("/reporte-inasistencias", response_class=HTMLResponse)
def reporte_inasistencias(request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario["rol"] != "admin":
        return RedirectResponse(url="/?msg=sin_permiso", status_code=303)

    ahora = datetime.now()
    citas = db.query(models.Cita).order_by(models.Cita.fecha_hora.desc()).all()
    inasistencias = [
        c for c in citas
        if c.estado == "No asistió" or (c.estado == "Programada" and c.fecha_hora < ahora)
    ]
    return templates.TemplateResponse(
        request=request,
        name="inasistencias.html",
        context={
            "inasistencias": inasistencias,
            "fecha_emision": ahora,
            "usuario": usuario,
        },
    )


@app.get("/pacientes/{paciente_id}", response_class=HTMLResponse)
def ver_paciente(paciente_id: int, request: Request, msg: str = "", db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")

    registros_db = db.query(models.OdontogramaRegistro).filter(
        models.OdontogramaRegistro.paciente_id == paciente_id
    ).all()
    odontograma_map = {str(r.pieza_dental): r for r in registros_db}

    evoluciones = db.query(models.Evolucion).filter(
        models.Evolucion.paciente_id == paciente_id
    ).order_by(models.Evolucion.fecha.desc()).all()

    cargos = db.query(models.Cargo).filter(
        models.Cargo.paciente_id == paciente_id
    ).order_by(models.Cargo.fecha.desc()).all()

    total_tratamientos = sum(c.valor for c in cargos)
    total_abonos = sum(c.abono for c in cargos)
    saldo_pendiente = max(0.0, total_tratamientos - total_abonos)

    return templates.TemplateResponse(
        request=request,
        name="paciente.html",
        context={
            "paciente": paciente,
            "dientes_sup": DIENTES_SUPERIORES,
            "dientes_inf": DIENTES_INFERIORES,
            "odontograma_map": odontograma_map,
            "estados_colores": ESTADOS_COLORES,
            "evoluciones": evoluciones,
            "cargos": cargos,
            "total_tratamientos": total_tratamientos,
            "total_abonos": total_abonos,
            "saldo_pendiente": saldo_pendiente,
            "msg": msg,
            "usuario": usuario,
        },
    )


@app.post("/pacientes/{paciente_id}/odontograma")
def guardar_diente(
    request: Request,
    paciente_id: int,
    pieza_dental: str = Form(""),
    estado: str = Form(...),
    observacion: str = Form(""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    if not pieza_dental.strip():
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=falta_diente", status_code=303)

    reg = db.query(models.OdontogramaRegistro).filter(
        models.OdontogramaRegistro.paciente_id == paciente_id,
        models.OdontogramaRegistro.pieza_dental == pieza_dental.strip(),
    ).first()

    if reg:
        reg.estado = estado
        reg.observacion = observacion.strip()
        reg.fecha_actualizacion = datetime.now()
    else:
        reg = models.OdontogramaRegistro(
            paciente_id=paciente_id,
            pieza_dental=pieza_dental.strip(),
            estado=estado,
            observacion=observacion.strip(),
        )
        db.add(reg)

    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/evoluciones")
def guardar_evolucion(
    request: Request,
    paciente_id: int,
    procedimiento: str = Form(...),
    notas: str = Form(""),
    proxima_indicacion: str = Form(""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    nueva = models.Evolucion(
        paciente_id=paciente_id,
        procedimiento=procedimiento.strip(),
        notas=notas.strip(),
        proxima_indicacion=proxima_indicacion.strip(),
        fecha=datetime.now(),
    )
    db.add(nueva)
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=evolucion_guardada", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos")
def guardar_cargo(
    request: Request,
    paciente_id: int,
    concepto: str = Form(...),
    valor: float = Form(0.0),
    abono: float = Form(0.0),
    lapso: str = Form("24 meses"),
    metodo_pago: str = Form("Efectivo"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    nuevo = models.Cargo(
        paciente_id=paciente_id,
        concepto=concepto.strip(),
        valor=float(valor or 0),
        abono=float(abono or 0),
        lapso=lapso.strip() or "24 meses",
        metodo_pago=metodo_pago,
        fecha=datetime.now(),
    )
    db.add(nuevo)
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos/{cargo_id}/editar")
def editar_cargo(
    request: Request,
    paciente_id: int,
    cargo_id: int,
    concepto: str = Form(...),
    valor: float = Form(0.0),
    abono: float = Form(0.0),
    lapso: str = Form("24 meses"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario["rol"] != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    cargo = db.query(models.Cargo).filter(
        models.Cargo.id == cargo_id,
        models.Cargo.paciente_id == paciente_id,
    ).first()
    if cargo:
        cargo.concepto = concepto.strip()
        cargo.valor = float(valor or 0)
        cargo.abono = float(abono or 0)
        cargo.lapso = lapso.strip() or "24 meses"
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_actualizado", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos/{cargo_id}/eliminar")
def eliminar_cargo(
    request: Request,
    paciente_id: int,
    cargo_id: int,
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario["rol"] != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    cargo = db.query(models.Cargo).filter(
        models.Cargo.id == cargo_id,
        models.Cargo.paciente_id == paciente_id,
    ).first()
    if cargo:
        db.delete(cargo)
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_eliminado", status_code=303)


@app.get("/pacientes/{paciente_id}/reporte", response_class=HTMLResponse)
def reporte_paciente(paciente_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario["rol"] != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")

    evoluciones = db.query(models.Evolucion).filter(
        models.Evolucion.paciente_id == paciente_id
    ).order_by(models.Evolucion.fecha.desc()).all()

    registros_db = db.query(models.OdontogramaRegistro).filter(
        models.OdontogramaRegistro.paciente_id == paciente_id
    ).order_by(models.OdontogramaRegistro.pieza_dental.asc()).all()

    cargos = db.query(models.Cargo).filter(
        models.Cargo.paciente_id == paciente_id
    ).order_by(models.Cargo.fecha.asc()).all()

    total_tratamientos = sum(c.valor for c in cargos)
    total_abonos = sum(c.abono for c in cargos)
    saldo_pendiente = max(0.0, total_tratamientos - total_abonos)

    return templates.TemplateResponse(
        request=request,
        name="reporte.html",
        context={
            "paciente": paciente,
            "evoluciones": evoluciones,
            "registros_odontograma": registros_db,
            "cargos": cargos,
            "total_tratamientos": total_tratamientos,
            "total_abonos": total_abonos,
            "saldo_pendiente": saldo_pendiente,
            "fecha_emision": datetime.now(),
            "usuario": usuario,
        },
    )