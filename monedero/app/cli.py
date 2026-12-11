import click

from .extensions import db
from .models import User


def register_cli(app):
    @app.cli.command("crear-admin")
    @click.argument("username")
    @click.option("--nombre", default="Administrador")
    @click.password_option("--password")
    def create_admin(username, nombre, password):
        """Crea un administrador (o restablece su contraseña si ya existe)."""
        user = User.query.filter_by(username=username.lower()).first()
        if not user:
            user = User(username=username.lower(), name=nombre)
            db.session.add(user)
        user.is_admin = True
        user.active = True
        user.set_password(password)
        db.session.commit()
        click.echo(f"Administrador '{username}' listo.")

    @app.cli.command("tareas")
    def tasks():
        """Caduca los contenedores vencidos y envía el informe si toca (para cron)."""
        from .reports import run_tasks
        click.echo(run_tasks())
