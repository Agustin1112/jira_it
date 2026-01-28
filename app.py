from gettext import install
from flask import Flask, flash, render_template, request, redirect, url_for
from flask_login import LoginManager, login_required, current_user
from extensions import db, login_manager
import os
from werkzeug.security import generate_password_hash, check_password_hash
from openpyxl import Workbook




app = Flask(__name__)

def construir_columnas_personales(tareas):
    ESTADOS = ["todo", "doing", "review", "done"]
    columnas = {e: [] for e in ESTADOS}

    for t in tareas:
        estado = t.estado if t.estado in ESTADOS else "todo"
        columnas[estado].append(t)

    return columnas

def construir_swimlanes(tareas):
    ESTADOS = ["todo", "doing", "review", "done"]
    swimlanes = {}

    for t in tareas:
        usuario = t.usuario.username if t.usuario else "Sin asignar"

        if usuario not in swimlanes:
            swimlanes[usuario] = {e: [] for e in ESTADOS}

        estado = t.estado if t.estado in ESTADOS else "todo"
        swimlanes[usuario][estado].append(t)

    return swimlanes

basedir = os.path.abspath(os.path.dirname(__file__))
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///' + os.path.join(basedir, 'instance', 'jira_it.db')
app.config['SECRET_KEY'] = 'jira-it-secret'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)
login_manager.init_app(app)
login_manager.login_view = "auth.login"


# DEBUG (AHORA sí es real)
print("🔥 Flask usando DB:", app.config["SQLALCHEMY_DATABASE_URI"])
print("📁 CWD:", os.getcwd())


from models import Actividad, Comentario, Dependencia, Subtarea, Usuario, Proyecto, Tarea
from models import Usuario

@login_manager.user_loader
def load_user(user_id):
    return Usuario.query.get(int(user_id))

from routes.auth import auth
app.register_blueprint(auth)

from models import Alerta

def generar_alertas(proyecto_id):
    hoy = date.today()

    # borrar alertas viejas
    Alerta.query.filter_by(proyecto_id=proyecto_id).delete()

    tareas = Tarea.query.filter_by(proyecto_id=proyecto_id).all()

    # 🔴 vencidas
    for t in tareas:
        if t.fecha_limite and t.fecha_limite < hoy and t.estado != "done":
            db.session.add(Alerta(
                mensaje=f"La tarea '{t.titulo}' está vencida",
                tipo="vencida",
                proyecto_id=proyecto_id,
                usuario_id=t.usuario_id
            ))

    # ⚠ alta prioridad sin asignar
    for t in tareas:
        if t.prioridad == "alta" and not t.usuario_id:
            db.session.add(Alerta(
                mensaje=f"La tarea '{t.titulo}' es crítica y no tiene responsable",
                tipo="prioridad",
                proyecto_id=proyecto_id
            ))

    # 📊 sobrecarga
    usuarios = Usuario.query.all()
    for u in usuarios:
        cantidad = Tarea.query.filter(
            Tarea.usuario_id == u.id,
            Tarea.estado != "done",
            Tarea.proyecto_id == proyecto_id
        ).count()

        if cantidad >= 5:
            db.session.add(Alerta(
                mensaje=f"{u.username} tiene {cantidad} tareas activas",
                tipo="carga",
                proyecto_id=proyecto_id,
                usuario_id=u.id
            ))

    db.session.commit()


@app.route("/")
def home():
    return redirect("/dashboard")

@app.route("/dashboard")
@login_required
def dashboard():

    if current_user.rol == "admin":
        proyectos = Proyecto.query.all()
    else:
        proyectos = (
            Proyecto.query
            .join(Tarea)
            .filter(Tarea.usuario_id == current_user.id)
            .distinct()
            .all()
        )

    return render_template("dashboard.html", proyectos=proyectos)


from datetime import date

from models import Alerta

from flask_login import login_required, current_user
from flask import render_template
from models import Proyecto, Usuario, Tarea, Sprint, Alerta



from sqlalchemy import or_

@app.route("/proyecto/<int:proyecto_id>")
@login_required
def ver_proyecto(proyecto_id):

    proyecto = Proyecto.query.get_or_404(proyecto_id)

    # =========================
    # 🔐 CONTROL DE ACCESO
    # =========================
    if current_user.rol != "admin":
        tiene_tareas = Tarea.query.filter_by(
            proyecto_id=proyecto.id,
            usuario_id=current_user.id
        ).first() is not None

        if not tiene_tareas:
            return "Acceso denegado", 403

    hoy = date.today()

    sprint = Sprint.query.filter_by(
        proyecto_id=proyecto.id,
        activo=True
    ).first()

    prioridad = request.args.get("prioridad")
    vencidas = request.args.get("vencidas")

    solo_mias = request.args.get("solo_mias")
    if solo_mias is None:
        solo_mias = "0" if current_user.rol == "admin" else "1"

    # =========================
    # QUERY BASE (CLAVE)
    # =========================
    query = Tarea.query.filter(
        Tarea.proyecto_id == proyecto.id
    )

    if sprint:
        query = query.filter(
            or_(
                Tarea.sprint_id == sprint.id,
                Tarea.sprint_id == None
            )
        )

    if prioridad:
        query = query.filter(Tarea.prioridad == prioridad)

    if vencidas:
        query = query.filter(Tarea.fecha_limite < hoy)

    if solo_mias == "1":
        query = query.filter(Tarea.usuario_id == current_user.id)

    # 🔥 ESTE ORDER BY ES EL PASO 3
    tareas = query.order_by(
        Tarea.estado,
        Tarea.orden
    ).all()

    # =========================
    # SWIMLANES
    # =========================
    ESTADOS = ["todo", "doing", "review", "done"]
    swimlanes = {}

    for t in tareas:
        usuario = t.usuario.username if t.usuario else "Sin asignar"

        if usuario not in swimlanes:
            swimlanes[usuario] = {e: [] for e in ESTADOS}

        estado = t.estado if t.estado in ESTADOS else "todo"
        swimlanes[usuario][estado].append(t)

    return render_template(
        "board.html",
        proyecto=proyecto,
        swimlanes=swimlanes,
        usuarios=Usuario.query.all()
    )







from datetime import datetime

@app.route("/crear_tarea/<int:proyecto_id>", methods=["POST"])
@login_required
def crear_tarea(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    # 🔐 Solo admin crea tareas
    if current_user.rol != "admin":
        return "No autorizado", 403

    # 📅 Fecha límite
    fecha = None
    fecha_str = request.form.get("fecha_limite")
    if fecha_str:
        fecha = datetime.strptime(fecha_str, "%Y-%m-%d").date()

    # 👤 Usuario asignado (FIX CRÍTICO)
    usuario_id = request.form.get("usuario_id")
    if not usuario_id:
        usuario_id = current_user.id

    # 📌 Orden automático
    ultimo_orden = (
        db.session.query(db.func.max(Tarea.orden))
        .filter(Tarea.proyecto_id == proyecto.id)
        .scalar()
    ) or 0

    tarea = Tarea(
        titulo=request.form["titulo"],
        descripcion=request.form.get("descripcion"),
        estado="todo",
        prioridad=request.form.get("prioridad", "media"),
        fecha_limite=fecha,
        proyecto_id=proyecto.id,
        usuario_id=int(usuario_id),
        orden=ultimo_orden + 1
    )

    db.session.add(tarea)
    db.session.commit()

    print("✅ TAREA CREADA:", tarea.id, "usuario:", tarea.usuario_id)

    return redirect(f"/proyecto/{proyecto_id}")







@app.route("/admin/usuarios", methods=["GET", "POST"])
@login_required
def admin_usuarios():
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]
        rol = request.form["rol"]

        # evitar duplicados
        if Usuario.query.filter_by(username=username).first():
            return "Usuario ya existe", 400

        u = Usuario(
            username=username,
            password=generate_password_hash(password),
            rol=rol
        )
        db.session.add(u)
        db.session.commit()

    usuarios = Usuario.query.order_by(Usuario.username).all()
    return render_template("admin_users.html", usuarios=usuarios)

@app.route("/metricas")
@login_required
def metricas():
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    from sqlalchemy import func

    por_estado = db.session.query(
        Tarea.estado, func.count(Tarea.id)
    ).group_by(Tarea.estado).all()

    por_usuario = db.session.query(
        Usuario.username, func.count(Tarea.id)
    ).join(Tarea).group_by(Usuario.username).all()

    por_proyecto = db.session.query(
        Proyecto.nombre, func.count(Tarea.id)
    ).join(Tarea).group_by(Proyecto.nombre).all()

    return render_template(
        "metricas.html",
        por_estado=por_estado,
        por_usuario=por_usuario,
        por_proyecto=por_proyecto
    )

from sqlalchemy import func
from datetime import date
from flask import jsonify

from sqlalchemy import func
from datetime import date
from flask import jsonify

@app.route("/api/metricas")
@login_required
def api_metricas():
    if current_user.rol != "admin":
        return "No autorizado", 403

    hoy = date.today()

    por_estado_raw = db.session.query(
        Tarea.estado, func.count(Tarea.id)
    ).group_by(Tarea.estado).all()

    por_usuario_raw = db.session.query(
        Usuario.username, func.count(Tarea.id)
    ).join(Tarea).group_by(Usuario.username).all()

    por_estado = [
        {"estado": e, "total": t} for e, t in por_estado_raw
    ]

    por_usuario = [
        {"usuario": u, "total": t} for u, t in por_usuario_raw
    ]

    vencidas = Tarea.query.filter(Tarea.fecha_limite < hoy).count()

    return jsonify({
        "por_estado": por_estado,
        "por_usuario": por_usuario,
        "vencidas": vencidas
    })


@app.route("/graficos")
@login_required
def graficos():
    if current_user.rol != "admin":
        return "No autorizado", 403
    return render_template("graficos.html")

from datetime import date, timedelta

@app.route("/api/burndown/<int:proyecto_id>")
@login_required
def api_burndown(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    if proyecto.usuario_id != current_user.id:
        return "No autorizado", 403

    hoy = date.today()
    dias = [hoy - timedelta(days=i) for i in range(14)]
    dias.reverse()

    data = []

    for d in dias:
        pendientes = Tarea.query.filter(
            Tarea.proyecto_id == proyecto.id,
            Tarea.fecha_limite <= d,
            Tarea.estado != "done"
        ).count()
        data.append({
            "fecha": d.strftime("%Y-%m-%d"),
            "pendientes": pendientes
        })

    return jsonify(data)

from models import Sprint
from datetime import date

@app.route("/crear_sprint/<int:proyecto_id>", methods=["POST"])
@login_required
def crear_sprint(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    if proyecto.usuario_id != current_user.id:
        return "No autorizado", 403

    nombre = request.form["nombre"]

    # Cerrar sprint anterior
    Sprint.query.filter_by(
        proyecto_id=proyecto.id,
        activo=True
    ).update({"activo": False})

    # Crear sprint nuevo
    sprint = Sprint(
        nombre=nombre,
        proyecto_id=proyecto.id,
        activo=True
    )
    db.session.add(sprint)
    db.session.commit()

    return redirect(f"/proyecto/{proyecto.id}")



@app.route("/api/velocidad/<int:proyecto_id>")
@login_required
def api_velocidad(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    if proyecto.usuario_id != current_user.id:
        return "No autorizado", 403

    sprints = Sprint.query.filter_by(proyecto_id=proyecto.id).order_by(Sprint.id).all()

    data = []
    for s in sprints:
        completadas = Tarea.query.filter_by(sprint_id=s.id, estado="done").count()
        data.append({
            "sprint": s.nombre,
            "completadas": completadas
        })

    return jsonify(data)

@app.route("/backlog/<int:proyecto_id>")
@login_required
def backlog(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    if proyecto.usuario_id != current_user.id:
        return "Acceso denegado", 403

    # Backlog = tareas que NO están en sprint
    tareas = Tarea.query.filter(
        Tarea.proyecto_id == proyecto.id,
        Tarea.sprint_id == None
    ).all()

    usuarios = Usuario.query.all()

    return render_template(
        "backlog.html",
        proyecto=proyecto,
        tareas=tareas,
        usuarios=usuarios
    )



@app.route("/agregar_a_sprint/<int:tarea_id>")
@login_required
def agregar_a_sprint(tarea_id):
    tarea = Tarea.query.get_or_404(tarea_id)

    if tarea.proyecto.usuario_id != current_user.id:
        return "Acceso denegado", 403

    sprint = Sprint.query.filter_by(
        proyecto_id=tarea.proyecto_id,
        activo=True
    ).first()

    if not sprint:
        return "No hay sprint activo", 400

    tarea.sprint_id = sprint.id
    db.session.commit()

    return redirect(f"/backlog/{tarea.proyecto_id}")

@app.route("/api/carga/<int:proyecto_id>")
@login_required
def api_carga(proyecto_id):
    proyecto = Proyecto.query.get_or_404(proyecto_id)

    if proyecto.usuario_id != current_user.id:
        return "No autorizado", 403

    sprint = Sprint.query.filter_by(proyecto_id=proyecto.id, activo=True).first()

    if not sprint:
        return jsonify([])

    data = db.session.query(
        Usuario.username,
        func.count(Tarea.id)
    ).join(Tarea).filter(
        Tarea.sprint_id == sprint.id,
        Tarea.estado != "done"
    ).group_by(Usuario.username).all()

    return jsonify([
        {"usuario": u, "tareas": t}
        for u, t in data
    ])


from datetime import datetime
from flask_login import login_required, current_user
from models import Tarea, Usuario, Subtarea, Actividad
from extensions import db


@app.route("/tarea/<int:tarea_id>", methods=["GET", "POST"])
@login_required
def ver_tarea(tarea_id):

    tarea = Tarea.query.get_or_404(tarea_id)

    if current_user.rol != "admin":
        puede_ver = (
            tarea.usuario_id == current_user.id or
            tarea.proyecto.usuario_id == current_user.id
        )
        if not puede_ver:
            return "No autorizado", 403

    # =========================
    # 💾 GUARDAR CAMBIOS
    # =========================
    if request.method == "POST":

        if "estado" in request.form:

            nuevo_estado = request.form.get("estado", tarea.estado)

            # 🔒 NO iniciar si bloqueada
            if nuevo_estado in ["doing", "review"] and tarea.esta_bloqueada():
                flash("⚠️ No se puede avanzar. La tarea está bloqueada.", "danger")
                return redirect(f"/tarea/{tarea.id}")

            # 📊 No finalizar si subtareas pendientes
            hechas, total = tarea.progreso_subtareas()
            if nuevo_estado == "done" and total > 0 and hechas < total:
                flash("⚠️ No se puede finalizar. Hay subtareas pendientes.", "danger")
                return redirect(f"/tarea/{tarea.id}")

            # =========================
            # 💾 GUARDAR
            # =========================
            estado_anterior = tarea.estado

            tarea.titulo = request.form.get("titulo", tarea.titulo)
            tarea.descripcion = request.form.get("descripcion", tarea.descripcion)
            tarea.estado = nuevo_estado
            tarea.prioridad = request.form.get("prioridad", tarea.prioridad)
            tarea.usuario_id = request.form.get("usuario_id", tarea.usuario_id)

            fecha = request.form.get("fecha_limite")
            tarea.fecha_limite = (
                datetime.strptime(fecha, "%Y-%m-%d").date()
                if fecha else None
            )

            db.session.add(Actividad(
                tipo="edicion",
                descripcion=f"Cambio de estado: {estado_anterior} → {nuevo_estado}",
                tarea_id=tarea.id,
                usuario_id=current_user.id
            ))

            # =========================
            # 🚀 AUTO DESBLOQUEO
            # =========================
            if nuevo_estado == "done":
                tarea.recalcular_bloqueos()

            db.session.commit()

        return redirect(f"/tarea/{tarea.id}")

    # =========================
    # 📊 PROGRESO SUBTAREAS
    # =========================
    total_subtareas = Subtarea.query.filter_by(tarea_id=tarea.id).count()
    subtareas_completadas = Subtarea.query.filter_by(
        tarea_id=tarea.id,
        estado="done"
    ).count()

    return render_template(
        "issue.html",
        tarea=tarea,
        usuarios=Usuario.query.all(),
        subtareas=tarea.subtareas,
        comentarios=tarea.comentarios,
        actividades=tarea.actividades,
        total_subtareas=total_subtareas,
        subtareas_completadas=subtareas_completadas
    )

@app.route("/api/asignar_tarea", methods=["POST"])
@login_required
def asignar_tarea():
    data = request.get_json()

    tarea_id = data.get("tarea_id")
    usuario_id = data.get("usuario_id")

    tarea = Tarea.query.get_or_404(tarea_id)

    if tarea.proyecto.usuario_id != current_user.id:
        return {"error": "No autorizado"}, 403

    tarea.usuario_id = usuario_id if usuario_id != 0 else None
    db.session.commit()

    return {"ok": True}


from models import Subtarea

@app.route("/agregar_subtarea/<int:tarea_id>", methods=["POST"])
@login_required
def agregar_subtarea(tarea_id):
    tarea = Tarea.query.get_or_404(tarea_id)

    titulo = request.form.get("titulo")
    if not titulo:
        return redirect(f"/tarea/{tarea.id}")

    s = Subtarea(
        titulo=titulo,
        tarea_id=tarea.id,
        usuario_id=current_user.id,
        prioridad="media",
        estado="todo"   # 🔥 CLAVE
    )

    db.session.add(s)

    db.session.add(Actividad(
        tipo="subtarea",
        descripcion=f"Se creó la subtarea '{titulo}'",
        tarea_id=tarea.id,
        usuario_id=current_user.id
    ))

    db.session.commit()
    return redirect(f"/tarea/{tarea.id}")





@app.route("/subtarea/<int:subtarea_id>", methods=["POST"])
@login_required
def editar_subtarea(subtarea_id):
    s = Subtarea.query.get_or_404(subtarea_id)

    if s.tarea.proyecto.usuario_id != current_user.id:
        return "No autorizado", 403

    s.titulo = request.form.get("titulo", s.titulo)
    s.estado = request.form.get("estado", s.estado)
    s.prioridad = request.form.get("prioridad", s.prioridad)
    s.usuario_id = request.form.get("usuario_id", s.usuario_id)

    db.session.add(Actividad(
        tipo="subtarea",
        descripcion=f"Se editó la subtarea '{s.titulo}'",
        tarea_id=s.tarea_id,
        usuario_id=current_user.id
    ))

    db.session.commit()
    return redirect(f"/tarea/{s.tarea_id}")

@app.route("/subtarea/<int:subtarea_id>/estado", methods=["POST"])
@login_required
def cambiar_estado_subtarea(subtarea_id):
    subtarea = Subtarea.query.get_or_404(subtarea_id)
    tarea = subtarea.tarea
    proyecto = tarea.proyecto

    # 🔐 CONTROL DE ACCESO CORRECTO
    if current_user.rol != "admin":
        if (
            proyecto.usuario_id != current_user.id and
            tarea.usuario_id != current_user.id and
            subtarea.usuario_id != current_user.id
        ):
            return "No autorizado", 403

    subtarea.estado = request.form["estado"]

    db.session.commit()
    return redirect(f"/tarea/{tarea.id}")



from flask import jsonify

@app.route("/api/mover_tarea/<int:tarea_id>", methods=["POST"])
@login_required
def api_mover_tarea(tarea_id):
    tarea = Tarea.query.get_or_404(tarea_id)
    data = request.get_json()
    nuevo_estado = data.get("estado")

    if nuevo_estado == "done" and tarea.esta_bloqueada():
        return jsonify({"error": "La tarea está bloqueada"}), 400

    tarea.estado = nuevo_estado
    db.session.commit()
    return jsonify({"ok": True})

from datetime import date
from sqlalchemy import or_
from models import Tarea, Proyecto, Usuario

@app.route("/admin/tareas")
@login_required
def admin_tareas():
    # 🔒 Solo admin
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    hoy = date.today()

    # Filtros
    usuario_id = request.args.get("usuario")
    proyecto_id = request.args.get("proyecto")
    estado = request.args.get("estado")
    bloqueadas = request.args.get("bloqueadas")
    vencidas = request.args.get("vencidas")

    query = Tarea.query

    if usuario_id:
        query = query.filter(Tarea.usuario_id == usuario_id)

    if proyecto_id:
        query = query.filter(Tarea.proyecto_id == proyecto_id)

    if estado:
        query = query.filter(Tarea.estado == estado)

    if bloqueadas:
        query = query.filter(Tarea.bloqueada == True)

    if vencidas:
        query = query.filter(
            Tarea.fecha_limite != None,
            Tarea.fecha_limite < hoy,
            Tarea.estado != "done"
        )

    tareas = query.order_by(Tarea.id.desc()).all()

    return render_template(
        "admin_tareas.html",
        tareas=tareas,
        usuarios=Usuario.query.all(),
        proyectos=Proyecto.query.all()
    )

@app.route("/admin/reasignar/<int:tarea_id>", methods=["POST"])
@login_required
def admin_reasignar_tarea(tarea_id):
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    tarea = Tarea.query.get_or_404(tarea_id)

    nuevo_usuario_id = request.form.get("usuario_id")

    tarea.usuario_id = int(nuevo_usuario_id) if nuevo_usuario_id else None

    db.session.add(Actividad(
        tipo="usuario",
        descripcion=f"Admin reasignó la tarea a usuario ID {nuevo_usuario_id}",
        tarea_id=tarea.id,
        usuario_id=current_user.id
    ))

    db.session.commit()

    return redirect("/admin/tareas")

from models import TiempoTrabajo
from datetime import datetime

@app.route("/tarea/<int:tarea_id>/start")
@login_required
def start_tiempo(tarea_id):
    tarea = Tarea.query.get_or_404(tarea_id)

    # cerrar sesiones abiertas del usuario
    TiempoTrabajo.query.filter_by(
        tarea_id=tarea.id,
        usuario_id=current_user.id,
        fin=None
    ).update({"fin": datetime.utcnow()})

    t = TiempoTrabajo(
        tarea_id=tarea.id,
        usuario_id=current_user.id,
        inicio=datetime.utcnow()
    )

    db.session.add(t)

    db.session.add(Actividad(
        tipo="tiempo",
        descripcion="Inició trabajo en la tarea",
        tarea_id=tarea.id,
        usuario_id=current_user.id
    ))

    db.session.commit()
    return redirect(f"/tarea/{tarea.id}")

@app.route("/tarea/<int:tarea_id>/stop")
@login_required
def stop_tiempo(tarea_id):
    tiempo = TiempoTrabajo.query.filter_by(
        tarea_id=tarea_id,
        usuario_id=current_user.id,
        fin=None
    ).first()

    if tiempo:
        tiempo.fin = datetime.utcnow()

        db.session.add(Actividad(
            tipo="tiempo",
            descripcion="Pausó trabajo en la tarea",
            tarea_id=tarea_id,
            usuario_id=current_user.id
        ))

        db.session.commit()

    return redirect(f"/tarea/{tarea_id}")

from sqlalchemy import func
from datetime import timedelta

@app.route("/admin/tiempos")
@login_required
def admin_tiempos():
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    # Traemos solo tiempos cerrados
    registros = (
        db.session.query(
            Usuario.username,
            Tarea.titulo,
            func.sum(
                func.strftime('%s', TiempoTrabajo.fin) -
                func.strftime('%s', TiempoTrabajo.inicio)
            ).label("segundos")
        )
        .join(TiempoTrabajo.usuario)
        .join(TiempoTrabajo.tarea)
        .filter(TiempoTrabajo.fin.isnot(None))
        .group_by(Usuario.username, Tarea.titulo)
        .order_by(Usuario.username)
        .all()
    )

    data = {}
    for usuario, tarea, segundos in registros:
        if usuario not in data:
            data[usuario] = {
                "total": 0,
                "tareas": []
            }

        data[usuario]["total"] += segundos
        data[usuario]["tareas"].append({
            "tarea": tarea,
            "segundos": segundos
        })

    return render_template("admin_tiempos.html", data=data)

from openpyxl import Workbook
from flask import send_file
import io

@app.route("/admin/tareas/export")
@login_required
def exportar_tareas_excel():

    if current_user.rol != "admin":
        return "Acceso denegado", 403

    hoy = date.today()

    # mismos filtros que el panel
    usuario_id = request.args.get("usuario")
    proyecto_id = request.args.get("proyecto")
    estado = request.args.get("estado")
    bloqueadas = request.args.get("bloqueadas")
    vencidas = request.args.get("vencidas")

    query = Tarea.query

    if usuario_id:
        query = query.filter(Tarea.usuario_id == usuario_id)

    if proyecto_id:
        query = query.filter(Tarea.proyecto_id == proyecto_id)

    if estado:
        query = query.filter(Tarea.estado == estado)

    if bloqueadas:
        query = query.filter(Tarea.bloqueada == True)

    if vencidas:
        query = query.filter(
            Tarea.fecha_limite != None,
            Tarea.fecha_limite < hoy,
            Tarea.estado != "done"
        )

    tareas = query.all()

    # ===== Excel =====
    wb = Workbook()
    ws = wb.active
    ws.title = "Tareas"

    ws.append([
        "ID",
        "Tarea",
        "Proyecto",
        "Estado",
        "Prioridad",
        "Asignado",
        "Horas Totales",
        "Horas por usuario"
    ])

    for t in tareas:
        desglose = t.tiempo_por_usuario()
        detalle = ", ".join(
            f"{user}: {seg//3600}h {(seg%3600)//60}m"
            for user, seg in desglose.items()
        )

        ws.append([
            t.id,
            t.titulo,
            t.proyecto.nombre if t.proyecto else "",
            t.estado,
            t.prioridad,
            t.usuario.username if t.usuario else "Sin asignar",
            t.tiempo_total_legible(),
            detalle
        ])

    # archivo en memoria
    output = io.BytesIO()
    wb.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="tareas_jira_it.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

@app.route("/mis-tareas")
@login_required
def mis_tareas():
    tareas = Tarea.query.filter_by(usuario_id=current_user.id).all()
    return render_template("mis_tareas.html", tareas=tareas)

@app.route("/mi_trabajo")
@login_required
def mi_trabajo():
    if current_user.rol == "admin":
        return redirect("/admin/board")

    tareas = (
        Tarea.query
        .filter(Tarea.usuario_id == current_user.id)
        .order_by(Tarea.estado, Tarea.orden)
        .all()
    )

    swimlanes = construir_swimlanes(tareas)

    return render_template(
        "board.html",
        proyecto=None,
        swimlanes=swimlanes,
        usuarios=[],
        usuario_filtrado=None,
        modo="usuario"
    )




@app.route("/admin/board")
@login_required
def admin_board():
    if current_user.rol != "admin":
        return "Acceso denegado", 403

    usuario_filtrado = request.args.get("usuario")

    query = Tarea.query
    if usuario_filtrado:
        query = query.filter(Tarea.usuario_id == usuario_filtrado)

    tareas = query.order_by(
        Tarea.usuario_id,
        Tarea.estado,
        Tarea.orden
    ).all()

    swimlanes = construir_swimlanes(tareas)

    return render_template(
        "board.html",
        proyecto=None,
        swimlanes=swimlanes,
        usuarios=Usuario.query.all(),
        usuario_filtrado=usuario_filtrado,
        modo="admin"
    )

@app.route("/dependencia", methods=["POST"])
@login_required
def crear_dependencia():
    origen_id = request.form["origen_id"]
    destino_id = request.form["destino_id"]

    if origen_id == destino_id:
        return "No puede depender de sí misma", 400

    d = Dependencia(
        tarea_origen_id=origen_id,
        tarea_destino_id=destino_id
    )

    db.session.add(d)
    db.session.commit()

    return redirect(f"/tarea/{destino_id}")




@app.route("/crear_proyecto", methods=["POST"])
@login_required
def crear_proyecto():

    if current_user.rol != "admin":
        return "No autorizado", 403

    p = Proyecto(
        nombre=request.form["nombre"],
        descripcion=request.form["descripcion"],
        usuario_id=current_user.id
    )

    db.session.add(p)
    db.session.commit()

    return redirect("/dashboard")


@app.route("/api/reordenar_tareas", methods=["POST"])
@login_required
def reordenar_tareas():

    data = request.get_json()
    estado = data.get("estado")
    orden = data.get("orden", [])

    tareas_modificadas = []

    for item in orden:
        tarea = Tarea.query.get(item["id"])
        if not tarea:
            continue

        if current_user.rol != "admin" and tarea.usuario_id != current_user.id:
            continue

        # 🔒 bloqueo
        if estado in ["doing", "review", "done"] and tarea.esta_bloqueada():
            return {"ok": False, "error": f"La tarea '{tarea.titulo}' está bloqueada"}

        tarea.orden = item["orden"]
        tarea.estado = estado
        tareas_modificadas.append(tarea)

    db.session.commit()

    # 🔄 limpiar cache ORM
    db.session.expire_all()

    desbloqueadas = []

    # 🔓 revisar TODAS las tareas que dependan de las modificadas
    for tarea in tareas_modificadas:
        dependencias = Dependencia.query.filter_by(tarea_origen_id=tarea.id).all()

        for dep in dependencias:
            destino = Tarea.query.get(dep.tarea_destino_id)

            if destino and not destino.esta_bloqueada():
                desbloqueadas.append(destino.id)

    return {
        "ok": True,
        "desbloqueadas": list(set(desbloqueadas))
    }


@app.route("/api/subtarea/check", methods=["POST"])
@login_required
def api_subtarea_check():
    data = request.get_json()
    subtarea = Subtarea.query.get_or_404(data["subtarea_id"])

    tarea = subtarea.tarea

    # 🔐 permisos correctos
    if current_user.rol != "admin":
        if (
            tarea.usuario_id != current_user.id and
            subtarea.usuario_id != current_user.id
        ):
            return {"error": "No autorizado"}, 403

    subtarea.estado = data["estado"]
    db.session.commit()

    return {"ok": True}

@app.route("/tarea/<int:tarea_id>/bloquear", methods=["POST"])
@login_required
def bloquear_tarea(tarea_id):
    tarea = Tarea.query.get_or_404(tarea_id)

    tarea_origen_id = int(request.form["tarea_origen_id"])

    # Evitar duplicados
    existe = Dependencia.query.filter_by(
        tarea_origen_id=tarea_origen_id,
        tarea_destino_id=tarea.id
    ).first()

    if not existe:
        dep = Dependencia(
            tarea_origen_id=tarea_origen_id,
            tarea_destino_id=tarea.id
        )
        db.session.add(dep)
        db.session.commit()

    return redirect(f"/tarea/{tarea.id}")





if __name__ == "__main__":
    app.run(debug=True)
