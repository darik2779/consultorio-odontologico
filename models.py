from sqlalchemy import Column, Integer, String, Date, DateTime, ForeignKey, Text, Float
from sqlalchemy.orm import relationship
from datetime import datetime
from database import Base

class Usuario(Base):
    __tablename__ = "usuarios"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password = Column(String(120), nullable=False)
    rol = Column(String(20), nullable=False, default="usuario")  # "admin" o "usuario"


class Paciente(Base):
    __tablename__ = "pacientes"

    id = Column(Integer, primary_key=True, index=True)
    cedula = Column(String(20), unique=True, index=True, nullable=False)
    nombres = Column(String(150), nullable=False)
    telefono = Column(String(30))
    email = Column(String(100))
    fecha_nacimiento = Column(Date, nullable=True)
    alergias = Column(Text, default="Ninguna")
    enfermedades_base = Column(Text, default="Ninguna")

    citas = relationship("Cita", back_populates="paciente", cascade="all, delete-orphan")
    evoluciones = relationship("Evolucion", back_populates="paciente", cascade="all, delete-orphan")
    odontograma = relationship("OdontogramaRegistro", back_populates="paciente", cascade="all, delete-orphan")
    cargos = relationship("Cargo", back_populates="paciente", cascade="all, delete-orphan")


class Cita(Base):
    __tablename__ = "citas"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False)
    fecha_hora = Column(DateTime, nullable=False)
    motivo = Column(String(200), nullable=False)
    estado = Column(String(30), default="Programada")  # Programada, Asistió, No asistió

    paciente = relationship("Paciente", back_populates="citas")


class Evolucion(Base):
    __tablename__ = "evoluciones"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False)
    fecha = Column(DateTime, default=datetime.now)
    procedimiento = Column(String(200), nullable=False)
    notas = Column(Text, default="")
    proxima_indicacion = Column(String(200), default="")

    paciente = relationship("Paciente", back_populates="evoluciones")


class OdontogramaRegistro(Base):
    __tablename__ = "odontograma_registros"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False)
    pieza_dental = Column(String(10), nullable=False)
    estado = Column(String(50), default="Sano")
    observacion = Column(Text, default="")
    fecha_actualizacion = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    paciente = relationship("Paciente", back_populates="odontograma")


class Cargo(Base):
    __tablename__ = "cargos"

    id = Column(Integer, primary_key=True, index=True)
    paciente_id = Column(Integer, ForeignKey("pacientes.id"), nullable=False)
    fecha = Column(DateTime, default=datetime.now)
    concepto = Column(String(200), nullable=False)
    valor = Column(Float, default=0.0)
    abono = Column(Float, default=0.0)
    lapso = Column(String(100), default="24 meses")
    metodo_pago = Column(String(50), default="Efectivo")

    paciente = relationship("Paciente", back_populates="cargos")