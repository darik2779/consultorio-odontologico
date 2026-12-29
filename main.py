import hashlib
import re
from datetime import datetime
from typing import Optional

from fastapi import Depends, FastAPI, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import or_
from sqlalchemy.orm import Session

import models
from database import Base, SessionLocal, engine

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Consultorio Odontológico")
templates = Jinja2Templates(directory="templates")

OdontogramaModel = (
    getattr(models, "Odontograma", None)
    or getattr(models, "RegistroOdontograma", None)
    or getattr(models, "OdontogramaRegistro", None)
    or getattr(models, "PiezaDental", None)
    or getattr(models, "Diente", None)
)
if OdontogramaModel is None:
    raise ImportError("No se encontró el modelo de odontograma en models.py.")


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def normalizar_cedula(cedula: str) -> str:
    if not cedula:
        return ""
    return re.sub(r"[^0-9A-Za-z]", "", cedula).upper()


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verificar_password(plain_password: str, stored_password: str) -> bool:
    if not stored_password:
        return False
    return stored_password == hash_password(plain_password) or stored_password == plain_password


def obtener_usuario_actual(request: Request, db: Session) -> Optional[models.Usuario]:
    username = request.cookies.get("session_user")
    if not username:
        return None
    return db.query(models.Usuario).filter(models.Usuario.username == username).first()


def inicializar_admin():
    db = SessionLocal()
    try:
        admin = db.query(models.Usuario).filter(models.Usuario.username == "admin").first()
        if not admin:
            nuevo_admin = models.Usuario(
                username="admin",
                password=hash_password("admin123"),
                rol="admin",
            )
            db.add(nuevo_admin)
            db.commit()
    finally:
        db.close()


inicializar_admin()

DIENTES_SUP = [18, 17, 16, 15, 14, 13, 12, 11, 21, 22, 23, 24, 25, 26, 27, 28]
DIENTES_INF = [48, 47, 46, 45, 44, 43, 42, 41, 31, 32, 33, 34, 35, 36, 37, 38]

ESTADOS_COLORES = {
    "Sano": "bg-white text-slate-800 border-slate-300",
    "Caries": "bg-red-100 text-red-800 border-red-400",
    "Resina": "bg-blue-100 text-blue-800 border-blue-400",
    "Corona": "bg-amber-100 text-amber-800 border-amber-400",
    "Endodoncia": "bg-purple-100 text-purple-800 border-purple-400",
    "Extracción": "bg-slate-200 text-slate-800 border-slate-500",
    "Ausente": "bg-slate-300 text-slate-800 border-slate-500",
    "Implante": "bg-emerald-100 text-emerald-800 border-emerald-500",
}


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request, msg: str = ""):
    return templates.TemplateResponse(request=request, name="login.html", context={"msg": msg})


@app.post("/login")
def login(username: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(models.Usuario).filter(models.Usuario.username == username.strip()).first()
    if not user or not verificar_password(password, user.password):
        return RedirectResponse(url="/login?msg=error", status_code=303)
    response = RedirectResponse(url="/", status_code=303)
    response.set_cookie(key="session_user", value=user.username, httponly=True, samesite="lax")
    return response


@app.get("/logout")
def logout():
    response = RedirectResponse(url="/login", status_code=303)
    response.delete_cookie("session_user")
    return response


@app.get("/cambiar-clave", response_class=HTMLResponse)
def cambiar_clave_form(request: Request, msg: str = "", db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(
        request=request, name="cambiar_clave.html", context={"usuario": usuario, "msg": msg}
    )


@app.post("/cambiar-clave")
def cambiar_clave(
    request: Request,
    clave_actual: str = Form(...),
    clave_nueva: str = Form(...),
    clave_confirmar: str = Form(...),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if not verificar_password(clave_actual, usuario.password):
        return RedirectResponse(url="/cambiar-clave?msg=clave_incorrecta", status_code=303)
    if clave_nueva != clave_confirmar:
        return RedirectResponse(url="/cambiar-clave?msg=no_coinciden", status_code=303)
    usuario.password = hash_password(clave_nueva)
    db.commit()
    return RedirectResponse(url="/cambiar-clave?msg=actualizada", status_code=303)


@app.get("/", response_class=HTMLResponse)
def inicio(
    request: Request,
    q: str = Query(default=""),
    msg: str = Query(default=""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    consulta = db.query(models.Paciente)
    if q.strip():
        termino = f"%{q.strip()}%"
        consulta = consulta.filter(
            or_(models.Paciente.nombres.ilike(termino), models.Paciente.cedula.ilike(termino))
        )
    pacientes = consulta.order_by(models.Paciente.nombres.asc()).all()

    saldos = {}
    for p in pacientes:
        cargos = db.query(models.Cargo).filter(models.Cargo.paciente_id == p.id).all()
        saldos[p.id] = max(0.0, sum(c.valor or 0.0 for c in cargos) - sum(c.abono or 0.0 for c in cargos))

    citas_pendientes = (
        db.query(models.Cita)
        .filter(models.Cita.estado == "Pendiente")
        .order_by(models.Cita.fecha_hora.asc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "usuario": usuario,
            "pacientes": pacientes,
            "saldos": saldos,
            "citas_pendientes": citas_pendientes,
            "q": q,
            "msg": msg,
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
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    ced_norm = normalizar_cedula(cedula)
    for p in db.query(models.Paciente).all():
        if normalizar_cedula(p.cedula) == ced_norm:
            return RedirectResponse(url="/?msg=cedula_duplicada", status_code=303)

    nuevo = models.Paciente(
        cedula=cedula.strip(),
        nombres=nombres.strip().upper(),
        telefono=telefono.strip(),
        email=email.strip(),
        alergias=alergias.strip() or "Ninguna",
        enfermedades_base=enfermedades_base.strip() or "Ninguna",
    )
    db.add(nuevo)
    db.commit()
    return RedirectResponse(url="/?msg=paciente_guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/eliminar")
def eliminar_paciente(paciente_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario.rol != "admin":
        return RedirectResponse(url="/?msg=sin_permiso", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if paciente:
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
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    try:
        dt = datetime.fromisoformat(fecha_hora)
    except ValueError:
        dt = datetime.now()

    cita = models.Cita(paciente_id=paciente_id, fecha_hora=dt, motivo=motivo.strip(), estado="Pendiente")
    db.add(cita)
    db.commit()
    return RedirectResponse(url="/?msg=cita_guardada", status_code=303)


@app.post("/citas/{cita_id}/atendida")
def marcar_cita_atendida(cita_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    cita = db.query(models.Cita).filter(models.Cita.id == cita_id).first()
    if cita:
        cita.estado = "Atendida"
        db.commit()
    return RedirectResponse(url="/?msg=cita_atendida", status_code=303)


@app.post("/citas/{cita_id}/eliminar")
def eliminar_cita(cita_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    cita = db.query(models.Cita).filter(models.Cita.id == cita_id).first()
    if cita:
        db.delete(cita)
        db.commit()
    return RedirectResponse(url="/?msg=cita_eliminada", status_code=303)


@app.get("/inasistencias", response_class=HTMLResponse)
def ver_inasistencias(request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    citas = (
        db.query(models.Cita)
        .filter(models.Cita.estado.in_(["No asistió", "Cancelada", "Pendiente"]))
        .order_by(models.Cita.fecha_hora.desc())
        .all()
    )
    return templates.TemplateResponse(
        request=request, name="inasistencias.html", context={"usuario": usuario, "citas": citas}
    )


@app.get("/pacientes/{paciente_id}", response_class=HTMLResponse)
def ver_paciente(
    paciente_id: int,
    request: Request,
    msg: str = Query(default=""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")

    registros_odontograma = (
        db.query(OdontogramaModel).filter(OdontogramaModel.paciente_id == paciente_id).all()
    )
    odontograma_map = {str(r.pieza_dental): r for r in registros_odontograma}

    evoluciones = (
        db.query(models.Evolucion)
        .filter(models.Evolucion.paciente_id == paciente_id)
        .order_by(models.Evolucion.fecha.desc())
        .all()
    )

    cargos = (
        db.query(models.Cargo)
        .filter(models.Cargo.paciente_id == paciente_id)
        .order_by(models.Cargo.fecha.asc())
        .all()
    )
    total_tratamientos = sum(c.valor or 0.0 for c in cargos)
    total_abonos = sum(c.abono or 0.0 for c in cargos)
    saldo_pendiente = max(0.0, total_tratamientos - total_abonos)

    return templates.TemplateResponse(
        request=request,
        name="paciente.html",
        context={
            "usuario": usuario,
            "paciente": paciente,
            "dientes_sup": DIENTES_SUP,
            "dientes_inf": DIENTES_INF,
            "estados_colores": ESTADOS_COLORES,
            "odontograma_map": odontograma_map,
            "evoluciones": evoluciones,
            "cargos": cargos,
            "total_tratamientos": total_tratamientos,
            "total_abonos": total_abonos,
            "saldo_pendiente": saldo_pendiente,
            "msg": msg,
        },
    )


@app.post("/pacientes/{paciente_id}/odontograma")
def guardar_odontograma(
    paciente_id: int,
    request: Request,
    pieza_dental: str = Form(...),
    estado: str = Form(...),
    observacion: str = Form(""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    pieza = pieza_dental.strip()
    reg = (
        db.query(OdontogramaModel)
        .filter(OdontogramaModel.paciente_id == paciente_id, OdontogramaModel.pieza_dental == pieza)
        .first()
    )
    if reg:
        reg.estado = estado
        reg.observacion = observacion.strip()
    else:
        db.add(
            OdontogramaModel(
                paciente_id=paciente_id,
                pieza_dental=pieza,
                estado=estado,
                observacion=observacion.strip(),
            )
        )
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/evoluciones")
def crear_evolucion(
    paciente_id: int,
    request: Request,
    procedimiento: str = Form(...),
    notas: str = Form(""),
    proxima_indicacion: str = Form(""),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    db.add(
        models.Evolucion(
            paciente_id=paciente_id,
            procedimiento=procedimiento.strip(),
            notas=notas.strip(),
            proxima_indicacion=proxima_indicacion.strip(),
            fecha=datetime.now(),
        )
    )
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=evolucion_guardada", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos")
def crear_cargo(
    paciente_id: int,
    request: Request,
    concepto: str = Form(...),
    valor: float = Form(0.0),
    abono: float = Form(0.0),
    lapso: str = Form("24 meses"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)

    db.add(
        models.Cargo(
            paciente_id=paciente_id,
            concepto=concepto.strip(),
            valor=float(valor or 0.0),
            abono=float(abono or 0.0),
            lapso=lapso.strip(),
            fecha=datetime.now(),
        )
    )
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos/{cargo_id}/editar")
def editar_cargo(
    paciente_id: int,
    cargo_id: int,
    request: Request,
    concepto: str = Form(...),
    valor: float = Form(...),
    abono: float = Form(...),
    lapso: str = Form("24 meses"),
    db: Session = Depends(get_db),
):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario.rol != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    cargo = (
        db.query(models.Cargo)
        .filter(models.Cargo.id == cargo_id, models.Cargo.paciente_id == paciente_id)
        .first()
    )
    if cargo:
        cargo.concepto = concepto.strip()
        cargo.valor = float(valor)
        cargo.abono = float(abono)
        cargo.lapso = lapso.strip()
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_actualizado", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos/{cargo_id}/eliminar")
def eliminar_cargo(paciente_id: int, cargo_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario.rol != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    cargo = (
        db.query(models.Cargo)
        .filter(models.Cargo.id == cargo_id, models.Cargo.paciente_id == paciente_id)
        .first()
    )
    if cargo:
        db.delete(cargo)
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_eliminado", status_code=303)


@app.get("/pacientes/{paciente_id}/reporte", response_class=HTMLResponse)
def reporte_paciente(paciente_id: int, request: Request, db: Session = Depends(get_db)):
    usuario = obtener_usuario_actual(request, db)
    if not usuario:
        return RedirectResponse(url="/login", status_code=303)
    if usuario.rol != "admin":
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=sin_permiso", status_code=303)

    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if not paciente:
        raise HTTPException(status_code=404, detail="Paciente no encontrado")

    cargos = (
        db.query(models.Cargo)
        .filter(models.Cargo.paciente_id == paciente_id)
        .order_by(models.Cargo.fecha.asc())
        .all()
    )
    total_tratamientos = sum(c.valor or 0.0 for c in cargos)
    total_abonos = sum(c.abono or 0.0 for c in cargos)
    saldo_pendiente = max(0.0, total_tratamientos - total_abonos)

    registros_odontograma = (
        db.query(OdontogramaModel).filter(OdontogramaModel.paciente_id == paciente_id).all()
    )
    hallazgos_odontograma = [o for o in registros_odontograma if (o.estado or "Sano") != "Sano"]

    evoluciones = (
        db.query(models.Evolucion)
        .filter(models.Evolucion.paciente_id == paciente_id)
        .order_by(models.Evolucion.fecha.desc())
        .all()
    )

    return templates.TemplateResponse(
        request=request,
        name="reporte.html",
        context={
            "usuario": usuario,
            "paciente": paciente,
            "cargos": cargos,
            "total_tratamientos": total_tratamientos,
            "total_abonos": total_abonos,
            "saldo_pendiente": saldo_pendiente,
            "registros_odontograma": registros_odontograma,
            "hallazgos_odontograma": hallazgos_odontograma,
            "evoluciones": evoluciones,
            "fecha_emision": datetime.now(),
        },
    )