from flask import Blueprint, render_template, request, redirect, flash
from flask_login import login_user, logout_user
from models import Usuario
from extensions import db
from werkzeug.security import check_password_hash


auth = Blueprint("auth", __name__)

@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        user = Usuario.query.filter_by(username=request.form["username"]).first()

        if user and check_password_hash(user.password, request.form["password"]):
            login_user(user)
            return redirect("/dashboard")

        flash("Usuario o contraseña incorrectos")

    return render_template("login.html")




@auth.route("/logout")
def logout():
    logout_user()
    return redirect("/login")
