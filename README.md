# Kotoba 言葉

Un diccionario de japonés sin conexión, construido sobre los datos abiertos del [Electronic Dictionary Research and Development Group](https://www.edrdg.org/) (EDRDG), las mismas fuentes en las que se apoya [Jisho.org](https://jisho.org/about).

Kotoba descarga los ficheros del diccionario en tu máquina, construye con ellos bases de datos SQLite locales y responde consultas por kanji, kana o significado, sin acceso a la red y sin extraer datos de ninguna web. Es una biblioteca de Python con interfaz de línea de comandos; sobre el mismo núcleo se pueden añadir otros frontales (un servidor MCP, una API, una página web).

> **Estado: alfa.** Funcionan la consulta de palabras (JMdict), de nombres propios (JMnedict) y de kanji (KANJIDIC2). Están previstos los radicales, la segmentación de texto y el servidor MCP; consulta la [hoja de ruta](#hoja-de-ruta).

## Índice

- [Características](#características)
- [Instalación](#instalación)
- [Primeros pasos](#primeros-pasos)
  - [1. Construir las bases de datos](#1-construir-las-bases-de-datos)
  - [2. Buscar palabras](#2-buscar-palabras)
  - [3. Buscar nombres propios](#3-buscar-nombres-propios)
  - [4. Buscar kanji](#4-buscar-kanji)
  - [5. Comprobar el origen de los datos](#5-comprobar-el-origen-de-los-datos)
- [Referencia de la línea de comandos](#referencia-de-la-línea-de-comandos)
- [Cómo funcionan las búsquedas](#cómo-funcionan-las-búsquedas)
- [Los datos](#los-datos)
  - [Fuentes](#fuentes)
  - [Dónde se guardan](#dónde-se-guardan)
  - [Mantenerlos al día](#mantenerlos-al-día)
- [Uso como biblioteca de Python](#uso-como-biblioteca-de-python)
- [Licencias y atribución](#licencias-y-atribución)
- [Desarrollo](#desarrollo)
- [Hoja de ruta](#hoja-de-ruta)

## Características

- **Sin conexión y reproducible.** Las bases de datos se construyen con ficheros publicados por EDRDG y registran el SHA-256 del fichero del que proceden.
- **Palabras, nombres propios y kanji.** JMdict para el vocabulario, JMnedict para apellidos, nombres de pila, topónimos, empresas y obras, y KANJIDIC2 para los 13.108 kanji: trazos, radical, grado escolar, nivel JLPT, lecturas y significados.
- **Glosas en varios idiomas.** El JMdict completo trae glosas en inglés y, para una parte de las entradas, también en español, alemán, francés, ruso, húngaro, neerlandés, sueco y esloveno. Las que no son inglesas son menos fiables; consulta [Cómo funcionan las búsquedas](#cómo-funcionan-las-búsquedas).
- **Núcleo pequeño.** Python 3.11 o posterior y solo la biblioteca estándar; no hay dependencias en tiempo de ejecución.
- **Genérico.** Nada en Kotoba está atado a un proyecto concreto; nació para ayudar a traducir videojuegos japoneses, pero es una herramienta de diccionario de uso general.

## Instalación

Kotoba todavía no está en PyPI. Desde un clon de este repositorio:

```text
pip install .
```

Esto instala el comando `kotoba` y el paquete de Python `kotoba`.

## Primeros pasos

### 1. Construir las bases de datos

```text
kotoba build
```

Descarga JMdict (unos 22 MB), JMnedict (unos 12 MB) y KANJIDIC2 (unos 1,5 MB) y construye una base de datos para cada uno. Tarda unos minutos en total, según la máquina (menos de un minuto para las palabras en un equipo normal y unos 10 segundos para los kanji). Para construir solo una, usa `--source words`, `--source names` o `--source kanji`; para reducir el tamaño de la base de palabras, `--languages eng,spa`. Todas las opciones están en la [referencia](#referencia-de-la-línea-de-comandos).

### 2. Buscar palabras

Busca por kanji, por kana (hiragana y katakana son intercambiables) o por significado:

```text
$ kotoba lookup 魔法使い --limit 1 --lang spa,eng
魔法使い 【まほうつかい】 [común]
  formas: 魔法使い, 魔法遣い (rK), 魔法使 (sK), 魔法つかい (sK), まほう使い (sK)
  eng 1. (n) magician; wizard; sorcerer; witch; mage
  spa 1. mago; hechicero; brujo

$ kotoba lookup "to eat" --limit 2 --lang eng
喫する 【きっする】 [común]
  eng 1. (vs-s, vt) to eat; to drink; to smoke; to take
  eng 2. (vs-s, vt) to suffer (e.g. defeat); to receive a blow

召し上がる 【めしあがる】 [común]
  formas: 召し上がる, 召しあがる (sK), 召上がる (sK), 召し上る (sK)
  eng 1. (v5r, vt) [hon] to eat; to drink
```

Los mensajes, la ayuda y las etiquetas del programa están en español. Lo que sigue en inglés procede de los datos de JMdict, no del programa: las glosas inglesas, las descripciones de las etiquetas y los códigos de etiqueta y de idioma (`eng`, `spa`). El texto de ayuda propio de `argparse` (`usage:`, `options:`) también sale en inglés.

Los códigos entre corchetes y paréntesis son etiquetas de JMdict: `n` sustantivo, `vt` verbo transitivo, `hon` lenguaje honorífico, `sK` forma de kanji solo para búsqueda, `rK` forma de kanji poco usada. Las descripciones completas están en la base de datos (tabla `tag`).

### 3. Buscar nombres propios

Añade `--source names`. Funciona igual que con las palabras, pero en lugar de la categoría gramatical se muestra el tipo de nombre (`surname` apellido, `place` topónimo, `given` nombre de pila, `company` empresa...):

```text
$ kotoba lookup 東京 --source names --limit 3
東京 【トンキン】
  eng 1. (place) Tonkin (Indo-China); (Gulf of) Tonkin

東京 【とうきょう】
  eng 1. (place, surname) Tokyo

東京 【とうけい】
  eng 1. (place) Luoyang, China

$ kotoba lookup やまだ --source names --limit 2
ヤマダ
  eng 1. (place) Yamada

安田 【やまだ】
  eng 1. (surname) Yamada
```

JMnedict solo trae traducciones inglesas.

### 4. Buscar kanji

Con `--source kanji`, la consulta puede ser un kanji, una lectura o un significado. Cada resultado es la ficha de un kanji: trazos, radical, grado, nivel JLPT, frecuencia, código Unicode, lecturas on y kun, nanori (lecturas que solo se usan en nombres) y significados por idioma.

```text
$ kotoba lookup 魔 --source kanji --lang spa,eng
魔
  trazos 21, radical 194, grado 8, JLPT 1, frecuencia 1514, U+9B54
  on: マ
  eng: witch; demon; evil spirit
  spa: demonio; espíritu maligno

$ kotoba lookup たべる --source kanji --limit 1 --lang spa
食
  trazos 9, radical 184, grado 2, JLPT 4, frecuencia 328, U+98DF
  on: ショク、ジキ
  kun: く.う、く.らう、た.べる、は.む
  nanori: ぐい
  spa: alimento; comida; eclipse; comer
```

- **Con kanji** (`魔食`), se muestra la ficha de cada kanji distinto, en el orden en que aparecen; el resto de la consulta se ignora, de modo que `食べる` da la ficha de `食`.
- **Con kana**, se buscan los kanji que tienen esa lectura, on, kun o nanori. En las lecturas kun, `.` separa la parte que se escribe con kana y `-` marca los prefijos y sufijos; para buscar no hacen falta, y `たべる` encuentra `た.べる`.
- **Con letras latinas**, se buscan los significados, igual que las glosas de las palabras.
- **Orden:** los kanji más frecuentes primero (la frecuencia es el puesto entre los 2.501 kanji más usados en el diario Mainichi Shimbun, así que 1 es el más frecuente), después el grado escolar y el número de trazos. Un significado exacto va antes que uno parcial.
- **Grado:** 1 a 6 son los kanji de la escuela primaria (kyōiku), 8 los de la secundaria que completan los de uso diario (jōyō), y 9 y 10 los permitidos en nombres (jinmeiyō). Faltan en los kanji más raros, igual que la frecuencia y el nivel JLPT, que es el anterior a 2010 (de 4, el más fácil, a 1).
- **Trazos:** si KANJIDIC2 da varios recuentos, el primero es el aceptado y los demás errores frecuentes, que se muestran como «a veces contados».

La ficha de texto es un resumen. Con `--json` se obtiene todo lo que guarda KANJIDIC2: los radicales de Nelson, los códigos en otros juegos de caracteres, las variantes, los números en veinticuatro diccionarios y cursos, los códigos de consulta (SKIP, cuatro esquinas...) y las lecturas chinas, coreanas y vietnamitas.

### 5. Comprobar el origen de los datos

`kotoba info` describe cada base construida: contenido, número de entradas, fecha del fichero de EDRDG, cuándo y con qué versión de Kotoba se construyó, URL de origen, SHA-256 y la atribución exigida por la licencia. Si la base tiene más de 30 días, avisa de que conviene actualizarla.

## Referencia de la línea de comandos

| Comando | Opción | Significado |
|---|---|---|
| `build` | `--source words\|names\|kanji\|all` | Qué construir: palabras (JMdict), nombres (JMnedict), kanji (KANJIDIC2) o todo. Por defecto, todo; o solo lo que tenga un fichero indicado con `--jmdict-file`, `--jmnedict-file` o `--kanjidic2-file`. |
| `build` | `--languages eng,spa` | Conserva solo las glosas de estos idiomas ([ISO 639-2](https://www.loc.gov/standards/iso639-2/)) en las palabras y los significados de los kanji; la base de palabras pasa de unos 200 MB a unos 100 MB. No afecta a los nombres. |
| `build` | `--refresh` | Pregunta a EDRDG si los ficheros han cambiado y descarga solo los que sí. |
| `build` | `--force` | Reconstruye aunque la base de datos ya esté al día. |
| `build` | `--jmdict-file FICHERO` | Construye las palabras desde un fichero JMdict local (plano o `.gz`) en lugar de descargarlo. |
| `build` | `--jmnedict-file FICHERO` | Construye los nombres desde un fichero JMnedict local (plano o `.gz`) en lugar de descargarlo. |
| `build` | `--kanjidic2-file FICHERO` | Construye los kanji desde un fichero KANJIDIC2 local (plano o `.gz`) en lugar de descargarlo. |
| `lookup` | `--source words\|names\|kanji` | Dónde buscar: palabras (por defecto), nombres propios o kanji. |
| `lookup` | `--lang spa,eng` | Idiomas en los que buscar y que mostrar (palabras y kanji). |
| `lookup` | `--limit N` | Número máximo de resultados (10 por defecto). |
| `lookup` | `--json` | Imprime los resultados en JSON. |
| todos | `--data-dir CARPETA` | Dónde se guardan las descargas y las bases de datos. |

`lookup` termina con el código 1 cuando no encuentra nada y con el 2 si hay un error; el resto de comandos, con 0 o con 2.

## Cómo funcionan las búsquedas

- **Con kana o kanji**, la consulta coincide primero con una forma escrita o una lectura exactas y después con las que empiezan por ella. El katakana y el hiragana se tratan igual, así que `パン` y `ぱん` son la misma consulta.
- **Con letras latinas**, se buscan las glosas (sin distinguir mayúsculas ni tildes, de modo que `senal` encuentra `señal`): primero la frase exacta, luego todas las palabras y, por último, la última palabra como prefijo. La entrada en rōmaji (`kotoba` como consulta para 言葉) todavía no está soportada.
- **Orden de los resultados:** por tipo de coincidencia, después por lo pronto que aparece el significado que coincide y, por último, con las entradas comunes primero. Los kanji tienen su propio orden, descrito en [Buscar kanji](#4-buscar-kanji).

Límites que conviene conocer:

- **Glosas que no son inglesas.** EDRDG las empareja con las cabezas de entrada japonesas de forma automática, sin alinear sentidos, así que pueden ser erróneas: por ejemplo, 漢語 aparece con «espada china». Compruébalas antes de fiarte de ellas.
- **Nombres con varias lecturas.** JMnedict no incluye datos de frecuencia, de modo que el orden entre lecturas de un mismo kanji es arbitrario: buscar `山田` muestra primero lecturas poco habituales. Busca por la lectura (`やまだ`) o sube `--limit`.

## Los datos

### Fuentes

| Fuente | Contenido | Fichero | Base de datos | Tamaño aproximado |
|---|---|---|---|---|
| [JMdict](https://www.edrdg.org/wiki/JMdict-EDICT_Dictionary_Project.html) | Palabras: 219.246 entradas | `JMdict.gz` (22 MB) | `kotoba.sqlite` | 200 MB (100 MB con `--languages eng,spa`) |
| [JMnedict](https://www.edrdg.org/enamdict/enamdict_doc.html) | Nombres propios: 743.692 entradas | `JMnedict.xml.gz` (12 MB) | `names.sqlite` | 215 MB |
| [KANJIDIC2](https://www.edrdg.org/wiki/KANJIDIC_Project.html) | Kanji: 13.108 caracteres | `kanjidic2.xml.gz` (1,5 MB) | `kanji.sqlite` | 19 MB |

Cifras del fichero de noviembre de 2026.

### Dónde se guardan

Por defecto, en el directorio de datos del usuario (`%LOCALAPPDATA%\kotoba` en Windows, `~/Library/Application Support/kotoba` en macOS, `$XDG_DATA_HOME/kotoba` o `~/.local/share/kotoba` en el resto). Define `KOTOBA_DATA_DIR` o pasa `--data-dir` para usar otra carpeta. Los ficheros descargados y las bases de datos nunca forman parte de este repositorio.

### Mantenerlos al día

La licencia de EDRDG exige que el software que usa sus ficheros ofrezca una forma de actualizarlos con regularidad. Ejecuta `kotoba build --refresh` al menos una vez al mes: solo descarga lo que ha cambiado y solo reconstruye lo que hace falta. `kotoba lookup` y `kotoba info` avisan cuando los datos tienen más de 30 días.

## Uso como biblioteca de Python

```python
from kotoba import paths
from kotoba.build.sources import JMNEDICT, KANJIDIC2
from kotoba.core.dictionary import Dictionary
from kotoba.core.kanji_dictionary import KanjiDictionary

data_dir = paths.resolve_data_dir()

# Palabras
with Dictionary(paths.database_path(data_dir)) as dictionary:
    for word in dictionary.lookup("言葉", languages={"spa"}, limit=3):
        print(word.headword, [reading.text for reading in word.readings])
        for sense in word.senses:
            print(" ", sense.language, [gloss.text for gloss in sense.glosses])

# Nombres propios: el mismo tipo, sobre la otra base de datos
with Dictionary(paths.database_path(data_dir, JMNEDICT)) as names:
    for name in names.lookup("東京", limit=3):
        print(name.headword, name.pos)

# Kanji: cada resultado es un KanjiCharacter
with KanjiDictionary(paths.database_path(data_dir, KANJIDIC2)) as kanji:
    for item in kanji.lookup("食", languages={"spa"}):
        print(item.literal, item.stroke_count, item.readings_of("ja_on"), [m.text for m in item.meanings])
```

La API no es estable antes de la versión 1.0.

## Licencias y atribución

El código de Kotoba se publica bajo la [licencia MIT](LICENSE). No incluye ningún dato de diccionario: los ficheros se descargan de EDRDG en tu máquina.

Este software usa los ficheros de diccionario JMdict, JMnedict y KANJIDIC2, propiedad del Electronic Dictionary Research and Development Group, usados conforme a la [licencia](https://www.edrdg.org/edrdg/licence.html) del Grupo (Creative Commons Attribution-ShareAlike 4.0). Las traducciones de JMdict a idiomas distintos del inglés están cubiertas por un copyright independiente que pertenece a sus compiladores.

**Los códigos SKIP de KANJIDIC2 son de uso no comercial.** Son obra de Jack Halpern y están bajo la licencia Creative Commons Attribution-NonCommercial-ShareAlike 4.0; otras partes de KANJIDIC2 también conservan el copyright de sus autores. Si usas la base de kanji en un producto comercial, ignora los códigos de consulta de tipo `skip` (campo `query_codes`). Consulta [NOTICE](NOTICE) para la atribución completa.

Una base de datos construida por Kotoba es una obra derivada bajo CC BY-SA 4.0, por lo que las bases de datos no se distribuyen con el código, y cada una registra la atribución en su tabla `meta`.

## Desarrollo

```text
pip install -e .
python -m unittest discover -s tests
```

Las pruebas no necesitan red: usan pequeñas muestras de JMdict, JMnedict y KANJIDIC2 escritas a mano en `tests/data/` y un servidor HTTP local. Los ficheros fuente están directamente en `src/` y se instalan como el paquete `kotoba`:

| Ruta | Propósito |
|---|---|
| `src/build/` | Descarga con caché y manifiesto, lectores de JMdict, JMnedict y KANJIDIC2, constructores de las bases de datos y el flujo de `build`. |
| `src/core/` | Esquemas de las bases de datos, consultas, utilidades de kana y tipos de resultado, independientes de cualquier frontal. |
| `src/cli.py` | El adaptador de línea de comandos. |
| `src/paths.py` | Ubicación de los datos locales. |

La documentación y los comentarios del código están en español; los identificadores (variables, funciones, módulos) están en inglés.

## Hoja de ruta

1. ✅ Palabras (JMdict) y nombres propios (JMnedict).
2. ✅ Kanji (KANJIDIC2). Pendiente: RADKFILE/KRADFILE (kanji por radicales).
3. Segmentación de texto con MeCab, para poder dividir una línea completa de japonés en palabras y consultarlas.
4. Un servidor MCP que exponga las consultas a asistentes de IA.
5. Frases de ejemplo de Tatoeba.
6. Opcionalmente, el orden de trazos de KanjiVG y, después, una API HTTP o una página web.
