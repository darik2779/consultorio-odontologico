from fastapi import FastAPI, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from sqlalchemy import or_
from datetime import datetime

import models
from database import engine, get_db

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Sistema Odontológico")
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


@app.get("/", response_class=HTMLResponse)
def inicio(request: Request, q: str = "", msg: str = "", db: Session = Depends(get_db)):
    query = db.query(models.Paciente)
    if q.strip():
        termino = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.Paciente.nombres.ilike(termino),
                models.Paciente.cedula.ilike(termino)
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
        }
    )


@app.post("/pacientes")
def crear_paciente(
    cedula: str = Form(...),
    nombres: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    alergias: str = Form("Ninguna"),
    enfermedades_base: str = Form("Ninguna"),
    db: Session = Depends(get_db)
):
    cedula_limpia = cedula.strip()
    existente = db.query(models.Paciente).filter(models.Paciente.cedula == cedula_limpia).first()
    if existente:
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
    db.commit()
    return RedirectResponse(url="/?msg=paciente_creado", status_code=303)


@app.post("/pacientes/{paciente_id}/actualizar")
def actualizar_paciente(
    paciente_id: int,
    cedula: str = Form(...),
    nombres: str = Form(...),
    telefono: str = Form(""),
    email: str = Form(""),
    alergias: str = Form("Ninguna"),
    enfermedades_base: str = Form("Ninguna"),
    db: Session = Depends(get_db)
):
    paciente = db.query(models.Paciente).filter(models.Paciente.id == paciente_id).first()
    if paciente:
        paciente.cedula = cedula.strip()
        paciente.nombres = nombres.strip()
        paciente.telefono = telefono.strip()
        paciente.email = email.strip()
        paciente.alergias = alergias.strip() or "Ninguna"
        paciente.enfermedades_base = enfermedades_base.strip() or "Ninguna"
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=paciente_actualizado", status_code=303)


@app.post("/pacientes/{paciente_id}/eliminar")
def eliminar_paciente(
    paciente_id: int,
    db: Session = Depends(get_db)
):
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
    paciente_id: int = Form(...),
    fecha_hora: str = Form(...),
    motivo: str = Form(...),
    db: Session = Depends(get_db)
):
    dt = datetime.fromisoformat(fecha_hora)
    nueva_cita = models.Cita(
        paciente_id=paciente_id,
        fecha_hora=dt,
        motivo=motivo.strip(),
        estado="Programada"
    )
    db.add(nueva_cita)
    db.commit()
    return RedirectResponse(url="/?msg=cita_creada", status_code=303)


@app.post("/citas/{cita_id}/estado")
def actualizar_estado_cita(
    cita_id: int,
    estado: str = Form(...),
    db: Session = Depends(get_db)
):
    cita = db.query(models.Cita).filter(models.Cita.id == cita_id).first()
    if cita:
        cita.estado = estado
        db.commit()
    return RedirectResponse(url="/?msg=cita_actualizada", status_code=303)


@app.get("/reporte-inasistencias", response_class=HTMLResponse)
def reporte_inasistencias(request: Request, db: Session = Depends(get_db)):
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
        }
    )


@app.get("/pacientes/{paciente_id}", response_class=HTMLResponse)
def ver_paciente(paciente_id: int, request: Request, msg: str = "", db: Session = Depends(get_db)):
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
        }
    )


@app.post("/pacientes/{paciente_id}/odontograma")
def guardar_diente(
    paciente_id: int,
    pieza_dental: str = Form(""),
    estado: str = Form(...),
    observacion: str = Form(""),
    db: Session = Depends(get_db)
):
    if not pieza_dental.strip():
        return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=falta_diente", status_code=303)

    reg = db.query(models.OdontogramaRegistro).filter(
        models.OdontogramaRegistro.paciente_id == paciente_id,
        models.OdontogramaRegistro.pieza_dental == pieza_dental.strip()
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
            observacion=observacion.strip()
        )
        db.add(reg)

    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/evoluciones")
def guardar_evolucion(
    paciente_id: int,
    procedimiento: str = Form(...),
    notas: str = Form(""),
    proxima_indicacion: str = Form(""),
    db: Session = Depends(get_db)
):
    nueva = models.Evolucion(
        paciente_id=paciente_id,
        procedimiento=procedimiento.strip(),
        notas=notas.strip(),
        proxima_indicacion=proxima_indicacion.strip(),
        fecha=datetime.now()
    )
    db.add(nueva)
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=evolucion_guardada", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos")
def guardar_cargo(
    paciente_id: int,
    concepto: str = Form(...),
    valor: float = Form(0.0),
    abono: float = Form(0.0),
    lapso: str = Form("24 meses"),
    metodo_pago: str = Form("Efectivo"),
    db: Session = Depends(get_db)
):
    nuevo = models.Cargo(
        paciente_id=paciente_id,
        concepto=concepto.strip(),
        valor=float(valor or 0),
        abono=float(abono or 0),
        lapso=lapso.strip() or "24 meses",
        metodo_pago=metodo_pago,
        fecha=datetime.now()
    )
    db.add(nuevo)
    db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_guardado", status_code=303)


@app.post("/pacientes/{paciente_id}/cargos/{cargo_id}/editar")
def editar_cargo(
    paciente_id: int,
    cargo_id: int,
    concepto: str = Form(...),
    valor: float = Form(0.0),
    abono: float = Form(0.0),
    lapso: str = Form("24 meses"),
    db: Session = Depends(get_db)
):
    cargo = db.query(models.Cargo).filter(
        models.Cargo.id == cargo_id,
        models.Cargo.paciente_id == paciente_id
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
    paciente_id: int,
    cargo_id: int,
    db: Session = Depends(get_db)
):
    cargo = db.query(models.Cargo).filter(
        models.Cargo.id == cargo_id,
        models.Cargo.paciente_id == paciente_id
    ).first()
    if cargo:
        db.delete(cargo)
        db.commit()
    return RedirectResponse(url=f"/pacientes/{paciente_id}?msg=cargo_eliminado", status_code=303)


@app.get("/pacientes/{paciente_id}/reporte", response_class=HTMLResponse)
def reporte_paciente(paciente_id: int, request: Request, db: Session = Depends(get_db)):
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
        }
    )