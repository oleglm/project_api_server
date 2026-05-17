import os
from datetime import datetime
from uuid import uuid4

from flask import Flask, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import LoginManager, UserMixin, current_user, login_required, login_user, logout_user
from flask_restful import Api, Resource
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename
from wtforms import DateField, PasswordField, SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "events.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER

db = SQLAlchemy(app)
api = Api(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Войдите в аккаунт, чтобы открыть эту страницу."


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    events = db.relationship("Event", backref="author", lazy=True)
    registrations = db.relationship("Registration", backref="user", lazy=True, cascade="all, delete-orphan")

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Event(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    city = db.Column(db.String(80), nullable=False)
    place = db.Column(db.String(120), nullable=False)
    event_date = db.Column(db.Date, nullable=False)
    description = db.Column(db.Text, nullable=False)
    image = db.Column(db.String(200))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)

    registrations = db.relationship("Registration", backref="event", lazy=True, cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "title": self.title,
            "category": self.category,
            "city": self.city,
            "place": self.place,
            "event_date": self.event_date.isoformat(),
            "description": self.description,
            "image": self.image,
            "author": self.author.name,
            "participants_count": len(self.registrations),
        }


class Registration(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    event_id = db.Column(db.Integer, db.ForeignKey("event.id"), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    __table_args__ = (db.UniqueConstraint("user_id", "event_id", name="unique_registration"),)


class RegisterForm(FlaskForm):
    name = StringField("Имя", validators=[DataRequired(), Length(min=2, max=80)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=120)])
    password = PasswordField("Пароль", validators=[DataRequired(), Length(min=6)])
    password_repeat = PasswordField("Повторите пароль", validators=[DataRequired(), EqualTo("password")])
    submit = SubmitField("Зарегистрироваться")


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Пароль", validators=[DataRequired()])
    submit = SubmitField("Войти")


class EventForm(FlaskForm):
    title = StringField("Название", validators=[DataRequired(), Length(min=3, max=120)])
    category = SelectField(
        "Категория",
        choices=[
            ("education", "Образование"),
            ("sport", "Спорт"),
            ("culture", "Культура"),
            ("volunteer", "Волонтерство"),
            ("other", "Другое"),
        ],
    )
    city = StringField("Город", validators=[DataRequired(), Length(max=80)])
    place = StringField("Место проведения", validators=[DataRequired(), Length(max=120)])
    event_date = DateField("Дата", validators=[DataRequired()])
    description = TextAreaField("Описание", validators=[DataRequired(), Length(min=10)])
    image = FileField("Афиша", validators=[Optional(), FileAllowed(ALLOWED_EXTENSIONS, "Можно загрузить png, jpg, jpeg или gif")])
    submit = SubmitField("Сохранить")


@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))


def save_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    filename = secure_filename(file_storage.filename)
    extension = filename.rsplit(".", 1)[-1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        return None
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    unique_name = f"{uuid4().hex}.{extension}"
    file_storage.save(os.path.join(app.config["UPLOAD_FOLDER"], unique_name))
    return unique_name


def can_edit(event):
    return current_user.is_authenticated and event.user_id == current_user.id


@app.route("/")
def index():
    category = request.args.get("category", "")
    city = request.args.get("city", "").strip()
    search = request.args.get("search", "").strip()

    query = Event.query.order_by(Event.event_date.asc())
    if category:
        query = query.filter(Event.category == category)
    if city:
        query = query.filter(Event.city.ilike(f"%{city}%"))
    if search:
        query = query.filter(Event.title.ilike(f"%{search}%"))

    events = query.all()
    return render_template("index.html", events=events, category=category, city=city, search=search)


@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = RegisterForm()
    if form.validate_on_submit():
        if User.query.filter_by(email=form.email.data).first():
            flash("Пользователь с таким email уже существует.", "danger")
            return render_template("register.html", form=form)
        user = User(name=form.name.data, email=form.email.data)
        user.set_password(form.password.data)
        db.session.add(user)
        db.session.commit()
        login_user(user)
        flash("Регистрация прошла успешно.", "success")
        return redirect(url_for("index"))
    return render_template("register.html", form=form)


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("index"))
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user and user.check_password(form.password.data):
            login_user(user)
            flash("Вы вошли в аккаунт.", "success")
            return redirect(url_for("index"))
        flash("Неверный email или пароль.", "danger")
    return render_template("login.html", form=form)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    flash("Вы вышли из аккаунта.", "info")
    return redirect(url_for("index"))


@app.route("/events/new", methods=["GET", "POST"])
@login_required
def create_event():
    form = EventForm()
    if form.validate_on_submit():
        event = Event(
            title=form.title.data,
            category=form.category.data,
            city=form.city.data,
            place=form.place.data,
            event_date=form.event_date.data,
            description=form.description.data,
            image=save_image(form.image.data),
            author=current_user,
        )
        db.session.add(event)
        db.session.commit()
        flash("Мероприятие добавлено.", "success")
        return redirect(url_for("event_detail", event_id=event.id))
    return render_template("event_form.html", form=form, title="Новое мероприятие")


@app.route("/events/<int:event_id>")
def event_detail(event_id):
    event = Event.query.get_or_404(event_id)
    registered = False
    if current_user.is_authenticated:
        registered = Registration.query.filter_by(user_id=current_user.id, event_id=event.id).first() is not None
    return render_template("event_detail.html", event=event, registered=registered)


@app.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
@login_required
def edit_event(event_id):
    event = Event.query.get_or_404(event_id)
    if not can_edit(event):
        abort(403)
    form = EventForm(obj=event)
    if form.validate_on_submit():
        event.title = form.title.data
        event.category = form.category.data
        event.city = form.city.data
        event.place = form.place.data
        event.event_date = form.event_date.data
        event.description = form.description.data
        new_image = save_image(form.image.data)
        if new_image:
            event.image = new_image
        db.session.commit()
        flash("Мероприятие обновлено.", "success")
        return redirect(url_for("event_detail", event_id=event.id))
    return render_template("event_form.html", form=form, title="Редактировать мероприятие")


@app.route("/events/<int:event_id>/delete", methods=["POST"])
@login_required
def delete_event(event_id):
    event = Event.query.get_or_404(event_id)
    if not can_edit(event):
        abort(403)
    db.session.delete(event)
    db.session.commit()
    flash("Мероприятие удалено.", "info")
    return redirect(url_for("index"))


@app.route("/events/<int:event_id>/join", methods=["POST"])
@login_required
def join_event(event_id):
    event = Event.query.get_or_404(event_id)
    registration = Registration.query.filter_by(user_id=current_user.id, event_id=event.id).first()
    if registration:
        db.session.delete(registration)
        flash("Вы отменили участие.", "info")
    else:
        db.session.add(Registration(user_id=current_user.id, event_id=event.id))
        flash("Вы записались на мероприятие.", "success")
    db.session.commit()
    return redirect(url_for("event_detail", event_id=event.id))


@app.route("/profile")
@login_required
def profile():
    my_events = Event.query.filter_by(user_id=current_user.id).order_by(Event.created_at.desc()).all()
    joined_events = [registration.event for registration in current_user.registrations]
    return render_template("profile.html", my_events=my_events, joined_events=joined_events)


class EventListResource(Resource):
    def get(self):
        events = Event.query.order_by(Event.event_date.asc()).all()
        return jsonify([event.to_dict() for event in events])


class EventResource(Resource):
    def get(self, event_id):
        event = Event.query.get_or_404(event_id)
        return jsonify(event.to_dict())


api.add_resource(EventListResource, "/api/events")
api.add_resource(EventResource, "/api/events/<int:event_id>")


@app.errorhandler(403)
def forbidden(error):
    return render_template("error.html", message="Нет доступа к этой странице."), 403


@app.errorhandler(404)
def not_found(error):
    return render_template("error.html", message="Страница не найдена."), 404


def create_demo_data():
    if User.query.first():
        return
    user = User(name="Демо пользователь", email="demo@example.com")
    user.set_password("123456")
    db.session.add(user)
    db.session.commit()
    events = [
        Event(
            title="Открытая лекция по веб-разработке",
            category="education",
            city="Москва",
            place="Лицей, кабинет 204",
            event_date=datetime(2026, 5, 25).date(),
            description="Встреча для тех, кто хочет понять, как устроены сайты и серверные приложения.",
            author=user,
        ),
        Event(
            title="Городской турнир по настольному теннису",
            category="sport",
            city="Москва",
            place="Спортивный зал школы",
            event_date=datetime(2026, 6, 2).date(),
            description="Любительский турнир для учеников и гостей. Участники делятся на группы по уровню.",
            author=user,
        ),
    ]
    db.session.add_all(events)
    db.session.commit()


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        create_demo_data()
    app.run(debug=True)
