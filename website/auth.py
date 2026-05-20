from flask import Blueprint, flash, render_template, redirect, url_for, request
from werkzeug.security import generate_password_hash, check_password_hash
from .models import User
from . import db
from flask_login import login_user, logout_user, login_required, current_user


auth = Blueprint('auth', __name__)

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get("email")
        password = request.form.get("password")
        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password, password):
            login_user(user, remember=True)
            flash("Logged in successfully!", category="success")
            return redirect(url_for('views.home'))
        else:
            flash("Invalid email or password.", category="error")

    return render_template("login.html")

@auth.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        username = request.form.get("username")
        email = request.form.get("email")
        password1 = request.form.get("password1")
        password2 = request.form.get("password2")

        email_exists = User.query.filter_by(email=email).first()
        username_exists = User.query.filter_by(username=username).first()

        if email_exists:
            flash("Email already exists.", category="error")
        elif username_exists:
            flash("Username already exists.", category="error")
        elif len(username) < 2:
            flash("Username must be at least 2 characters.", category="error")
        elif len(password1) < 6:
            flash("Password must be at least 6 characters.", category="error")
        elif password1 != password2:
            flash("Passwords do not match.", category="error")
        else:
            new_user = User(
                username=username,
                email=email,
                password=generate_password_hash(password1, method='pbkdf2:sha256')
            )
            db.session.add(new_user)
            db.session.commit()
            login_user(new_user, remember=True)
            flash("Account created! Please log in.", category="success")
            return redirect(url_for('views.home'))

    return render_template("signup.html")

@auth.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))
