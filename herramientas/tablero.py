"""Portada y tablero del perfil: lee los datos públicos de GitHub y dibuja las imágenes del README.

Tres pasos; cada uno se puede correr solo, desde la raíz del repositorio:

  py -X utf8 herramientas/tablero.py datos     lee lo público de GitHub y guarda tablero/datos.json
  py -X utf8 herramientas/tablero.py paneles   dibuja tablero/*.png con lo que diga datos.json
  py -X utf8 herramientas/tablero.py readme    escribe README.md con los textos alternativos al día

Sin argumento hace los tres, en ese orden.

Los números son una foto del momento en que se corre «datos». En GitHub los pone al día el flujo
.github/workflows/tablero.yml: corre los tres pasos cada 6 horas, al cambiar herramientas/ y con
el botón «Run workflow», y sube el resultado solo si algo cambió. Por eso basta editar este archivo
(la frase, los proyectos) y subirlo: las imágenes se rehacen allá.
«datos» no toca el archivo si lo público no cambió: el total, los días con contribuciones, los
lenguajes y los repositorios. La hora de lectura y el corrimiento diario del calendario no cuentan,
así que en días sin actividad el calendario se queda en la última foto.
Fechas y días van en UTC, que es como los muestra GitHub a quien entra sin sesión.
La portada usa una vista de la ciudad del sitio (herramientas/fondos/ciudad.jpg); si cambia la
ciudad, se saca otra vista y se reemplaza ese archivo.
Necesita Pillow (py -m pip install pillow). La fuente es Chakra Petch (herramientas/fuentes/OFL.txt).
"""
import datetime
import html
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

# --- Lo que se edita a mano ---------------------------------------------------
USUARIO = "DavidR935"
NOMBRE = "DAVID RANGEL"
SITIO = "https://davidr935.github.io"
LINKEDIN = "https://www.linkedin.com/in/david-rangel-acs/"
FRASE = "Mechatronics student. AI, machine learning and embedded systems."
# Con tablero, las cifras van en los paneles y la portada no las repite.
# False deja el README solo con la portada (que entonces sí lleva las cifras) y los dos enlaces.
CON_TABLERO = True
# Proyectos del sitio: (nombre, con qué está hecho). None = todavía sin señal.
PROYECTOS = [
    ("Zero to Driver", "NumPy"),
    ("Track Inspector", "Flask"),
    ("LoL Player Card", "Flask"),
    ("Victor Module Robot", None),
]

RAIZ = pathlib.Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "tablero"
DATOS = SALIDA / "datos.json"
FUENTES = pathlib.Path(__file__).resolve().parent / "fuentes"
FONDO = pathlib.Path(__file__).resolve().parent / "fondos" / "ciudad.jpg"

# --- Medidas y colores --------------------------------------------------------
# Todo se mide en puntos de un panel de 416 de ancho, que es como se ve en el README;
# la imagen se dibuja al triple para que quede nítida en pantallas densas.
ANCHO, ALTO, ALTO_PIE = 416, 344, 76
# La portada ocupa la fila entera: lo mismo que dos paneles y el espacio que GitHub deja entre ellos.
ANCHO_PORTADA = 836
ALTO_PORTADA = 436 if CON_TABLERO else 474   # sin la línea de cifras sobra ese renglón
ESCALA = 3
MARGEN = 26
DENTRO = ANCHO - 2 * MARGEN
ALTO_MAYUSCULA = 0.708  # de Chakra Petch, en proporción al tamaño de letra
# En el celular el panel se ve al 70 %: el texto normal (19.8) queda en 14 y la letra chica en 10.
CHICA = 14.5

NEGRO = (5, 3, 8)
BLANCO = (246, 242, 255)
ROJO = (255, 36, 68)
MORADO = (155, 77, 255)
MORADO_CLARO = (201, 166, 255)
MORADO_HONDO = (91, 43, 176)
TENUE = (126, 123, 132)   # blanco al 50 % sobre el negro
RAYA = (44, 41, 48)       # blanco al 16 % sobre el negro
CELDA = (29, 15, 48)      # morado al 16 % sobre el negro
MESES = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MESES_LARGOS = ["January", "February", "March", "April", "May", "June", "July", "August",
                "September", "October", "November", "December"]

_fuentes = {}


def fuente(peso, tam):
    clave = (peso, round(tam * ESCALA))
    if clave not in _fuentes:
        _fuentes[clave] = ImageFont.truetype(str(FUENTES / f"chakra-petch-{peso}.woff2"), clave[1])
    return _fuentes[clave]


def ancho_de(texto, peso, tam, espacio=0):
    """Ancho del texto en puntos del panel. «espacio» es el aire extra entre letras."""
    f = fuente(peso, tam)
    if not espacio:
        return f.getlength(texto) / ESCALA
    return sum(f.getlength(c) for c in texto) / ESCALA + espacio * (len(texto) - 1)


def tam_que_cabe(texto, peso, tam, maximo, espacio=0):
    """El tamaño pedido, o el mayor que deja el texto dentro de «maximo»."""
    while tam > 6 and ancho_de(texto, peso, tam, espacio) > maximo:
        tam -= 0.5
    return tam


class Panel:
    def __init__(self, alto=ALTO, ancho=ANCHO):
        self.alto, self.ancho = alto, ancho
        self.im = Image.new("RGB", (ancho * ESCALA, alto * ESCALA), NEGRO)
        self.d = ImageDraw.Draw(self.im)

    def texto(self, x, base, texto, peso, tam, color, espacio=0, derecha=False):
        """Escribe con la línea base en «base». Con derecha=True, «x» es el borde derecho."""
        f = fuente(peso, tam)
        ancho = ancho_de(texto, peso, tam, espacio)
        if derecha:
            x -= ancho
        if not espacio:
            self.d.text((x * ESCALA, base * ESCALA), texto, font=f, fill=color, anchor="ls")
        else:
            px = x * ESCALA
            for c in texto:
                self.d.text((px, base * ESCALA), c, font=f, fill=color, anchor="ls")
                px += f.getlength(c) + espacio * ESCALA
        return ancho

    def centrado(self, base, texto, peso, tam, color, espacio=0):
        return self.texto((self.ancho - ancho_de(texto, peso, tam, espacio)) / 2, base, texto, peso, tam, color, espacio)

    def caja(self, x, y, ancho, alto, color):
        x0, y0 = round(x * ESCALA), round(y * ESCALA)
        x1, y1 = round((x + ancho) * ESCALA), round((y + alto) * ESCALA)
        self.d.rectangle([x0, y0, max(x0, x1 - 1), max(y0, y1 - 1)], fill=color)

    def raya(self, y):
        self.caja(MARGEN, y, DENTRO, 1, RAYA)

    def numero(self, base, texto, tam):
        """La cifra grande, con su borde izquierdo alineado al margen."""
        tam = tam_que_cabe(texto, 700, tam, DENTRO, espacio=-tam * 0.018)
        # Cada cifra trae su propio aire a la izquierda (el 5 más que el 4): se mide la
        # tinta de la primera y se descuenta, para que todas arranquen donde el texto.
        f = fuente(700, tam)
        prueba = Image.new("L", (f.size * 2, f.size * 2), 0)
        ImageDraw.Draw(prueba).text((f.size // 2, f.size * 1.5), texto[0], font=f, fill=255, anchor="ls")
        tinta = prueba.point(lambda v: 255 * (v > 128)).getbbox()
        corrido = (tinta[0] - f.size // 2) / ESCALA if tinta else 0
        self.texto(MARGEN + 0.5 - corrido, base, texto, 700, tam, BLANCO, espacio=-tam * 0.018)

    def fila(self, arriba, izquierda, derecha, color_izq=BLANCO, color_der=MORADO_CLARO,
             peso_der=400, sangria=0):
        """Renglón de lista: texto a la izquierda, dato a la derecha y una raya debajo."""
        ancho_der = ancho_de(derecha, peso_der, 19.8)
        tam = tam_que_cabe(izquierda, 500, 19.8, DENTRO - sangria - ancho_der - 12)
        self.texto(MARGEN + sangria, arriba + 24.5, izquierda, 500, tam, color_izq)
        self.texto(ANCHO - MARGEN, arriba + 24.5, derecha, peso_der, 19.8, color_der, derecha=True)
        self.raya(arriba + 35)

    def nota(self, base, texto):
        self.texto(MARGEN, base, texto, 500, CHICA, TENUE, espacio=1.3)

    def guardar(self, nombre, foto=False):
        """PNG para los paneles planos; JPG para la portada, que lleva una foto de la ciudad."""
        ruta = SALIDA / f"{nombre}.{'jpg' if foto else 'png'}"
        if foto:
            self.im.save(ruta, quality=90, subsampling=0, optimize=True)
        else:
            self.im.save(ruta, optimize=True)
        print(f"  {ruta.relative_to(RAIZ).as_posix()}: {self.im.width}x{self.im.height}, "
              f"{ruta.stat().st_size / 1024:.0f} KB")


# --- 1. Datos -------------------------------------------------------------------
def pedir(url, como_json=True):
    cabeceras = {
        "User-Agent": "tablero-perfil",
        "Accept": "application/vnd.github+json" if como_json else "text/html",
    }
    # En GitHub Actions la API rechaza a quien llega sin identificarse; ahí el flujo presta un token.
    # Solo va a la API: la página de contribuciones se lee sin sesión, como la ve cualquiera.
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        cabeceras["Authorization"] = f"Bearer {token}"
    for intento in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=cabeceras), timeout=30) as r:
                cuerpo = r.read().decode("utf-8")
            break
        except urllib.error.HTTPError as e:
            if intento == 2 or (e.code < 500 and e.code != 429):
                raise
        except urllib.error.URLError:
            if intento == 2:
                raise
        time.sleep(5 * (intento + 1))  # un tropiezo de la red no debe tumbar la corrida
    return json.loads(cuerpo) if como_json else cuerpo


def lo_que_cuenta(datos):
    """Lo que hace distinta a una lectura: todo menos la hora en que se leyó y la ventana del
    calendario, que se mueven solas cada día."""
    return datos["contribuciones"]["total"], datos["contribuciones"]["dias"], datos["lenguajes"], datos["repos"]


def leer_datos():
    """Lee lo público de GitHub y lo deja en tablero/datos.json. Si nada de lo que cuenta cambió
    desde la lectura guardada, el archivo se queda como está."""
    repos = [r for r in pedir(f"https://api.github.com/users/{USUARIO}/repos?per_page=100&type=owner")
             if not r["private"]]
    for r in repos:
        if r["name"] == USUARIO:
            # A este repositorio también empuja el flujo que mantiene el tablero. Su fecha es la
            # del último commit de David, para que el tablero no cuente sus propias subidas.
            suyos = pedir(f"https://api.github.com/repos/{USUARIO}/{USUARIO}/commits?author={USUARIO}&per_page=1")
            if suyos:
                r["pushed_at"] = suyos[0]["commit"]["author"]["date"]
    repos.sort(key=lambda r: r["pushed_at"], reverse=True)
    lenguajes = {}
    for r in repos:
        if r["fork"]:
            continue  # el código de un fork no es de aquí
        for nombre, peso in pedir(f"https://api.github.com/repos/{USUARIO}/{r['name']}/languages").items():
            lenguajes[nombre] = lenguajes.get(nombre, 0) + peso

    pagina = pedir(f"https://github.com/users/{USUARIO}/contributions", como_json=False)
    fechas = {}
    for celda in re.findall(r"<td[^>]*ContributionCalendar-day[^>]*>", pagina):
        fecha, ident = re.search(r'data-date="([\d-]+)"', celda), re.search(r'\bid="([^"]+)"', celda)
        if fecha and ident:
            fechas[ident.group(1)] = fecha.group(1)
    dias = {}
    for ident, frase in re.findall(r'<tool-tip[^>]*\bfor="([^"]+)"[^>]*>([^<]+)</tool-tip>', pagina):
        cuenta = re.match(r"\s*([\d,]+) contribution", frase)
        if ident in fechas and cuenta:
            dias[fechas[ident]] = int(cuenta.group(1).replace(",", ""))
    titulo = re.search(r"([\d,]+)\s+contributions?\s+in the last year", pagina)
    assert fechas and titulo, "GitHub cambió la página de contribuciones: no encontré el calendario"
    total = int(titulo.group(1).replace(",", ""))
    assert dias or not total, "GitHub cambió la página de contribuciones: no encontré los días"
    if sum(dias.values()) != total:
        print(f"  aviso: los días suman {sum(dias.values())} y GitHub dice {total}; se usa {total}")

    datos = {
        "usuario": USUARIO,
        "leido": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
        "contribuciones": {"total": total, "desde": min(fechas.values()), "hasta": max(fechas.values()),
                           "dias": dict(sorted(dias.items()))},
        "lenguajes": dict(sorted(lenguajes.items(), key=lambda par: -par[1])),
        "repos": [{"nombre": r["name"], "empuje": r["pushed_at"][:10]} for r in repos],
    }
    if DATOS.exists() and lo_que_cuenta(cargar()) == lo_que_cuenta(datos):
        print(f"  sin cambios desde la lectura del {cargar()['leido']}: {DATOS.relative_to(RAIZ).as_posix()} queda igual")
        return
    SALIDA.mkdir(exist_ok=True)
    with open(DATOS, "w", encoding="utf-8", newline="") as f:
        f.write(json.dumps(datos, ensure_ascii=False, indent=1) + "\n")
    print(f"  {DATOS.relative_to(RAIZ).as_posix()}: {total} contribuciones, {len(repos)} repositorios, "
          f"{len(lenguajes)} lenguajes, leído {datos['leido']}")


def cargar():
    assert DATOS.exists(), "falta tablero/datos.json: corre primero «tablero.py datos»"
    with open(DATOS, encoding="utf-8", newline="") as f:
        return json.load(f)


def dia_mayor(datos):
    """(fecha, cuenta) del día con más contribuciones, o None si no hubo ninguna."""
    dias = datos["contribuciones"]["dias"]
    if not dias:
        return None
    fecha = max(dias, key=lambda k: (dias[k], k))
    return datetime.date.fromisoformat(fecha), dias[fecha]


def frase_del_dia(datos):
    mayor = dia_mayor(datos)
    if not mayor or mayor[1] < 2:
        return ""
    return f"{mayor[1]} of them on {MESES_LARGOS[mayor[0].month - 1]} {mayor[0].day}."


def porcentajes(datos, cuantos=4):
    """[(lenguaje, bytes, por ciento entero)]; los enteros suman 100 (resto mayor)."""
    pares = list(datos["lenguajes"].items())
    if len(pares) > cuantos + 1:
        pares = pares[:cuantos] + [("Other", sum(peso for _, peso in pares[cuantos:]))]
    total = sum(peso for _, peso in pares) or 1
    exactos = [peso * 100 / total for _, peso in pares]
    enteros = [int(e) for e in exactos]
    for i in sorted(range(len(pares)), key=lambda i: exactos[i] - enteros[i], reverse=True)[:100 - sum(enteros)]:
        enteros[i] += 1
    return [(nombre, peso, entero) for (nombre, peso), entero in zip(pares, enteros)]


# --- 2. Paneles -----------------------------------------------------------------
def panel_portada(datos):
    """La ciudad sola en lo oscuro y el nombre debajo; sin tablero, además una línea con tres cifras."""
    p = Panel(ALTO_PORTADA, ANCHO_PORTADA)
    # La vista se achica y se funde a negro hacia los lados y hacia arriba; bajo la banqueta se
    # apaga en un tramo corto. Queda una manzana encendida, no un fondo. Las fracciones salen de
    # mirar fondos/ciudad.jpg: si se cambia la vista, hay que volver a medirlas.
    fondo = Image.open(FONDO).convert("RGB")
    ancho_escena = round(ANCHO_PORTADA * 0.70 * ESCALA)
    escena = fondo.resize((ancho_escena, round(ancho_escena * fondo.height / fondo.width)), Image.LANCZOS)
    banqueta = 0.86                                               # altura de la banqueta en la vista
    cx, cy = escena.width * 0.49, escena.height * 0.56
    rx, ry = escena.width * 0.50, escena.height * 0.58
    def curva(v):                                                 # v: 0 en el centro, 255 en el borde
        m = min(1.0, max(0.0, (0.94 - v / 255) / 0.70))           # se apaga poco a poco: sin orilla a la vista
        return round(255 * (m * m * (3 - 2 * m)) ** 1.25)
    luz = Image.radial_gradient("L").resize((round(2 * rx), round(2 * ry)), Image.BICUBIC).point(curva)
    mascara = Image.new("L", escena.size, 0)
    mascara.paste(luz, (round(cx - rx), round(cy - ry)))
    suelo = Image.new("L", escena.size, 255)                      # el reflejo se apaga bajo la banqueta
    y0, y1 = escena.height * (banqueta + 0.01), escena.height * (banqueta + 0.115)
    lapiz = ImageDraw.Draw(suelo)
    for y in range(round(y0), escena.height):
        lapiz.line([(0, y), (escena.width, y)], fill=round(255 * max(0.0, 1 - (y - y0) / (y1 - y0)) ** 2))
    mascara = ImageChops.multiply(mascara, suelo)
    arriba = round(306 * ESCALA - escena.height * banqueta)       # la banqueta queda a 306 del borde de arriba
    p.im.paste(escena, ((p.im.width - escena.width) // 2, arriba), mascara)
    p.d = ImageDraw.Draw(p.im)

    lado = 30
    p.texto(lado, 34, SITIO.split("//")[1].upper(), 500, 13, TENUE, espacio=2.2)
    esquina = f"@{USUARIO.upper()}" if CON_TABLERO else f"SNAPSHOT {datos['leido'][:10]} UTC"
    p.texto(ANCHO_PORTADA - lado, 34, esquina, 500, 13, TENUE, espacio=2.2, derecha=True)
    p.centrado(376, NOMBRE, 500, 36, BLANCO, espacio=14)
    p.centrado(407, FRASE, 400, tam_que_cabe(FRASE, 400, 17, ANCHO_PORTADA - 2 * lado), MORADO_CLARO)

    if CON_TABLERO:
        p.guardar("portada", foto=True)
        return
    # Tres cifras en una línea, separadas por una raya.
    cifras = [(f"{datos['contribuciones']['total']:,}", "CONTRIBUTIONS"),
              (f"{len(datos['repos']):,}", "PUBLIC REPOS"),
              (str(len(PROYECTOS)), "PROJECTS")]
    aire, sep = 8, 28
    anchos = [ancho_de(n, 700, 25) + aire + ancho_de(t, 500, 18, 1.6) for n, t in cifras]
    x = (ANCHO_PORTADA - sum(anchos) - 2 * sep * (len(cifras) - 1)) / 2
    for i, (n, t) in enumerate(cifras):
        if i:
            p.caja(x - sep, 448 - 17, 1, 19, TENUE)
        x0 = x
        x += p.texto(x, 448, n, 700, 25, BLANCO) + aire
        p.texto(x, 448, t, 500, 18, MORADO_CLARO, espacio=1.6)
        x = x0 + anchos[i] + 2 * sep
    p.guardar("portada", foto=True)


def panel_contribuciones(datos):
    c = datos["contribuciones"]
    p = Panel()
    p.texto(MARGEN, 40, f"@{USUARIO} ON GITHUB", 500, 16.5, MORADO_CLARO, espacio=2)  # el nombre ya va en la portada
    p.numero(162, f"{c['total']:,}", 141)
    p.texto(MARGEN, 194, "CONTRIBUTIONS IN THE LAST YEAR", 500,
            tam_que_cabe("CONTRIBUTIONS IN THE LAST YEAR", 500, 19.8, DENTRO), BLANCO)
    p.texto(MARGEN, 221, frase_del_dia(datos), 400, 18.3, MORADO_CLARO)

    # El año, como lo dibuja GitHub: una columna por semana, de domingo a sábado.
    desde, hasta = datetime.date.fromisoformat(c["desde"]), datetime.date.fromisoformat(c["hasta"])
    semanas = (hasta - desde).days // 7 + 1
    hueco = 1.3
    lado = (DENTRO - hueco * (semanas - 1)) / semanas
    arriba = 243
    mayor = dia_mayor(datos)
    brillo = Image.new("RGB", p.im.size, (0, 0, 0))
    rojas, ultimo_rotulo = [], -99
    for i in range((hasta - desde).days + 1):
        dia = desde + datetime.timedelta(days=i)
        n = c["dias"].get(dia.isoformat(), 0)
        x, y = MARGEN + (i // 7) * (lado + hueco), arriba + (i % 7) * (lado + hueco)
        if mayor and n == mayor[1] and n >= 2:
            rojas.append((x, y))
            ImageDraw.Draw(brillo).rectangle(
                [round((x - 1) * ESCALA), round((y - 1) * ESCALA),
                 round((x + lado + 1) * ESCALA), round((y + lado + 1) * ESCALA)], fill=ROJO)
        else:
            p.caja(x, y, lado, lado, MORADO_CLARO if n >= 4 else MORADO if n >= 2 else MORADO_HONDO if n else CELDA)
        if dia.day == 1 and x - ultimo_rotulo >= 50 and x + 38 <= ANCHO - MARGEN:
            p.texto(x, arriba + 7 * lado + 6 * hueco + 22, MESES[dia.month - 1], 500, CHICA, TENUE, espacio=1.2)
            ultimo_rotulo = x
    # El día más cargado va en rojo y con resplandor, como un letrero encendido.
    p.im = ImageChops.screen(p.im, brillo.filter(ImageFilter.GaussianBlur(lado * ESCALA * 0.9)))
    p.d = ImageDraw.Draw(p.im)
    for x, y in rojas:
        p.caja(x, y, lado, lado, ROJO)
    p.guardar("contribuciones")


def panel_lenguajes(datos):
    p = Panel()
    p.texto(MARGEN, 40, "CODE IN PUBLIC REPOSITORIES", 500, 16.5, MORADO_CLARO, espacio=2)
    partes = porcentajes(datos)
    colores = [MORADO, MORADO_CLARO, MORADO_HONDO, BLANCO, TENUE]
    total = sum(peso for _, peso, _ in partes) or 1
    hueco, x = 1.6, MARGEN
    libre = DENTRO - hueco * (len(partes) - 1)
    for (nombre, peso, _), color in zip(partes, colores):
        tramo = max(2, libre * peso / total)
        p.caja(x, 58, tramo, 30, color)
        x += tramo + hueco
    for i, ((nombre, _, entero), color) in enumerate(zip(partes, colores)):
        arriba = 100 + 36 * i
        p.caja(MARGEN, arriba + 11.5, 13, 13, color)
        p.fila(arriba, nombre.upper(), f"{entero}%", color_der=BLANCO, peso_der=700, sangria=24)
    p.nota(294, "PUBLIC GITHUB DATA.")
    p.nota(312, f"SNAPSHOT {datos['leido'][:10]} UTC.")
    p.guardar("lenguajes")


def panel_repositorios(datos):
    p = Panel()
    repos = datos["repos"]
    p.numero(94, f"{len(repos):,}", 91.5)
    p.texto(MARGEN, 124, "PUBLIC REPOSITORIES", 500, 19.8, BLANCO)
    p.texto(ANCHO - MARGEN, 124, "LAST PUSH, UTC", 500, CHICA, TENUE, espacio=1.2, derecha=True)
    for i, r in enumerate(repos[:5]):
        p.fila(136 + 36 * i, r["nombre"], r["empuje"])
    p.guardar("repositorios")


def panel_proyectos():
    p = Panel()
    p.numero(94, str(len(PROYECTOS)), 91.5)
    p.texto(MARGEN, 124, "PROJECTS IN THE CITY", 500, 19.8, BLANCO)
    for i, (nombre, hecho_con) in enumerate(PROYECTOS[:4]):
        if hecho_con:
            p.fila(136 + 36 * i, nombre.upper(), hecho_con.upper())
        else:
            p.fila(136 + 36 * i, nombre.upper(), "NO SIGNAL", color_izq=TENUE, color_der=TENUE)
    p.nota(312, "SEE THEM AT " + SITIO.split("//")[1].upper())
    p.guardar("proyectos")


def panel_enlace(nombre, rotulo):
    p = Panel(ALTO_PIE)
    p.texto(MARGEN, ALTO_PIE / 2 + 26 * ALTO_MAYUSCULA / 2, rotulo, 700, 26, ROJO, espacio=0.8)
    p.guardar(nombre)


def dibujar():
    datos = cargar()
    SALIDA.mkdir(exist_ok=True)
    panel_portada(datos)
    panel_contribuciones(datos)
    panel_lenguajes(datos)
    panel_repositorios(datos)
    panel_proyectos()
    panel_enlace("linkedin", "LINKEDIN")
    panel_enlace("ciudad", "THE CITY")


# --- 3. README --------------------------------------------------------------------
def escribir_readme(destino=None, con_tablero=None):
    """Todo va en un solo párrafo: la portada llena la primera fila; de los paneles caben
    dos por fila en pantalla ancha (416 + 416 en los 846 de la columna) y uno en el celular."""
    datos = cargar()
    c = datos["contribuciones"]
    con_tablero = CON_TABLERO if con_tablero is None else con_tablero
    lenguajes = ", ".join(f"{nombre} {entero}%" for nombre, _, entero in porcentajes(datos))
    repos = ", ".join(r["nombre"] for r in datos["repos"][:5])
    proyectos = ", ".join(f"{n} ({h})" if h else f"{n} (no signal yet)" for n, h in PROYECTOS)
    perfil = f"https://github.com/{USUARIO}"
    foto = f"Public GitHub data, snapshot {datos['leido'][:10]} UTC."
    cifras = (f" {c['total']:,} contributions in the last year, {len(datos['repos'])} public repositories, "
              f"{len(PROYECTOS)} projects. {foto}")
    piezas = [
        ("portada.jpg", ANCHO_PORTADA, SITIO,
         f"{NOMBRE.title()}, @{USUARIO}. {FRASE}" + ("" if con_tablero else cifras)),
    ]
    if con_tablero:
        piezas += [
            ("contribuciones.png", ANCHO, SITIO,  # el perfil es la página donde ya está quien lo ve
             f"{c['total']:,} contributions in the last year. {frase_del_dia(datos)}".strip()),
            ("lenguajes.png", ANCHO, f"{perfil}?tab=repositories", f"Code in public repositories: {lenguajes}. {foto}"),
            ("repositorios.png", ANCHO, f"{perfil}?tab=repositories",
             f"{len(datos['repos'])} public repositories: {repos}."),
            ("proyectos.png", ANCHO, f"{SITIO}/#projects", f"{len(PROYECTOS)} projects in the city: {proyectos}."),
        ]
    piezas += [
        ("linkedin.png", ANCHO, LINKEDIN, "LinkedIn"),
        ("ciudad.png", ANCHO, SITIO, "The city: my projects, as signs in a neon city."),
    ]
    lineas = ["<!-- Generado por herramientas/tablero.py. Lo que se cambie aquí a mano se pierde al regenerarlo. -->",
              '<p align="center">']
    for archivo, ancho, enlace, alt in piezas:
        lineas.append(f'  <a href="{html.escape(enlace, quote=True)}"><img src="tablero/{archivo}" '
                      f'width="{ancho}" alt="{html.escape(alt, quote=True)}"></a>')
    lineas.append("</p>")
    destino = pathlib.Path(destino) if destino else RAIZ / "README.md"
    with open(destino, "w", encoding="utf-8", newline="") as f:
        f.write("\n".join(lineas) + "\n")
    print(f"  {destino.name}: {len(piezas)} imágenes")


if __name__ == "__main__":
    pasos = {"datos": leer_datos, "paneles": dibujar, "readme": escribir_readme}
    pedidos = sys.argv[1:] or list(pasos)
    assert all(p in pasos for p in pedidos), f"pasos válidos: {', '.join(pasos)}"
    for paso in pedidos:
        print(f"{paso}:")
        pasos[paso]()
