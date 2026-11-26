# Kotoba 言葉

Un diccionario de japonés sin conexión, construido sobre los datos abiertos del [Electronic Dictionary Research and Development Group](https://www.edrdg.org/) (EDRDG), las mismas fuentes en las que se apoya [Jisho.org](https://jisho.org/about).

Kotoba descarga los ficheros del diccionario en tu máquina, construye con ellos una base de datos SQLite local y responde consultas por kanji, kana o significado, sin acceso a la red y sin extraer datos de ninguna web. Es una biblioteca de Python con interfaz de línea de comandos; sobre el mismo núcleo se pueden añadir otros frontales (un servidor MCP, una API, una página web).

> **Estado: alfa.** La consulta de palabras con JMdict funciona. Están previstos los nombres propios, los kanji, los radicales, la segmentación de texto y el servidor MCP; consulta la [hoja de ruta](#hoja-de-ruta).

## Por qué

- **Sin conexión y reproducible.** La base de datos se construye con ficheros publicados por EDRDG y registra el SHA-256 del fichero del que procede.
- **Glosas en varios idiomas.** El JMdict completo trae glosas en inglés y, para una parte de las entradas, también en español, alemán, francés, ruso, húngaro, neerlandés, sueco y esloveno (unas 68.000 glosas en español en el fichero de noviembre de 2026). EDRDG empareja las glosas que no son inglesas con las cabezas de entrada japonesas de forma automática, sin alinear sentidos, así que son menos fiables que las inglesas: compruébalas antes de fiarte de ellas.
- **Núcleo pequeño.** Python 3.11 o posterior y solo la biblioteca estándar; no hay dependencias en tiempo de ejecución.
- **Genérico.** Nada en Kotoba está atado a un proyecto concreto; nació para ayudar a traducir videojuegos japoneses, pero es una herramienta de diccionario de uso general.

## Instalación

Kotoba todavía no está en PyPI. Desde un clon de este repositorio:

```text
pip install .
```

Esto instala el comando `kotoba` y el paquete de Python `kotoba`.

## Primeros pasos

Descarga JMdict (unos 22 MB) y construye la base de datos (un minuto o menos, según la máquina):

```text
kotoba build
```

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

Los mensajes, la ayuda y las etiquetas del programa están en español. Lo que sigue en inglés procede de los datos de JMdict, no del programa: las glosas inglesas, las descripciones de las etiquetas y los códigos de etiqueta y de idioma (`eng`, `spa`). El texto de ayuda propio de `argparse` (`usage:`, `options:`) también sale en inglés. Los códigos entre corchetes y paréntesis son etiquetas de JMdict: `n` sustantivo, `vt` verbo transitivo, `hon` lenguaje honorífico, `sK` forma de kanji solo para búsqueda, `rK` forma de kanji poco usada. `kotoba info` muestra la atribución, y las descripciones completas de las etiquetas están en la base de datos (tabla `tag`).

Opciones útiles:

| Comando | Opción | Significado |
|---|---|---|
| `build` | `--languages eng,spa` | Conserva solo las glosas de estos idiomas ([ISO 639-2](https://www.loc.gov/standards/iso639-2/)); la base de datos pasa de unos 200 MB a unos 100 MB. |
| `build` | `--refresh` | Pregunta a EDRDG si JMdict ha cambiado y lo descarga solo si es así. |
| `build` | `--force` | Reconstruye aunque la base de datos ya esté al día. |
| `build` | `--jmdict-file FICHERO` | Construye desde un fichero JMdict local (plano o `.gz`) en lugar de descargarlo. |
| `lookup` | `--lang spa,eng` | Idiomas en los que buscar y que mostrar. |
| `lookup` | `--limit N` | Número máximo de resultados (10 por defecto). |
| `lookup` | `--json` | Imprime los resultados en JSON. |
| todos | `--data-dir CARPETA` | Dónde se guardan las descargas y la base de datos. |

`kotoba info` muestra de dónde proceden los datos, su fecha y su antigüedad. `lookup` termina con el código 1 cuando no encuentra nada y con el 2 si hay un error.

### Dónde se guardan los datos

Por defecto, en el directorio de datos del usuario (`%LOCALAPPDATA%\kotoba` en Windows, `~/Library/Application Support/kotoba` en macOS, `$XDG_DATA_HOME/kotoba` o `~/.local/share/kotoba` en el resto). Define `KOTOBA_DATA_DIR` o pasa `--data-dir` para usar otra carpeta. Los ficheros descargados y la base de datos nunca forman parte de este repositorio.

### Mantener los datos al día

La licencia de EDRDG exige que el software que usa sus ficheros ofrezca una forma de actualizarlos con regularidad. Ejecuta `kotoba build --refresh` al menos una vez al mes; `kotoba lookup` y `kotoba info` avisan cuando los datos tienen más de 30 días.

## Cómo funcionan las búsquedas

- Una consulta con kana o kanji coincide primero con una forma escrita o una lectura exactas y después con las palabras que empiezan por ella. El katakana y el hiragana se tratan igual, así que `パン` y `ぱん` son la misma consulta.
- Una consulta en letras latinas busca en las glosas (sin distinguir mayúsculas ni tildes, de modo que `senal` encuentra `señal`): primero la frase exacta, luego todas las palabras y, por último, la última palabra como prefijo.
- Los resultados se ordenan por tipo de coincidencia, después por lo pronto que aparece el significado que coincide y, por último, con las palabras comunes primero.

La entrada en rōmaji (`kotoba` como consulta para 言葉) todavía no está soportada.

## API de Python

```python
from kotoba import paths
from kotoba.core.dictionary import Dictionary

with Dictionary(paths.database_path(paths.resolve_data_dir())) as dictionary:
    for word in dictionary.lookup("言葉", languages={"spa"}):
        print(word.headword, [reading.text for reading in word.readings])
        for sense in word.senses:
            print(" ", sense.language, [gloss.text for gloss in sense.glosses])
```

La API no es estable antes de la versión 1.0.

## Datos y licencias

El código de Kotoba se publica bajo la [licencia MIT](LICENSE). No incluye ningún dato del diccionario: los ficheros se descargan de EDRDG en tu máquina.

Este software usa el fichero de diccionario JMdict, propiedad del Electronic Dictionary Research and Development Group, usado conforme a la [licencia](https://www.edrdg.org/edrdg/licence.html) del Grupo (Creative Commons Attribution-ShareAlike 4.0). Las traducciones a idiomas distintos del inglés están cubiertas por un copyright independiente que pertenece a sus compiladores. Consulta [NOTICE](NOTICE) para la atribución completa.

Una base de datos construida por Kotoba es una obra derivada bajo CC BY-SA 4.0, por lo que las bases de datos no se distribuyen con el código, y cada una registra la atribución en su tabla `meta`.

## Desarrollo

```text
pip install -e .
python -m unittest discover -s tests
```

Las pruebas no necesitan red: usan una pequeña muestra de JMdict escrita a mano en `tests/data/` y un servidor HTTP local. Los ficheros fuente están directamente en `src/` y se instalan como el paquete `kotoba`:

| Ruta | Propósito |
|---|---|
| `src/build/` | Descarga con caché y manifiesto, lector de JMdict, constructor de la base de datos y el flujo de `build`. |
| `src/core/` | Esquema de la base de datos, consultas, utilidades de kana y tipos de resultado, independientes de cualquier frontal. |
| `src/cli.py` | El adaptador de línea de comandos. |
| `src/paths.py` | Ubicación de los datos locales. |

La documentación y los comentarios del código están en español; los identificadores (variables, funciones, módulos) están en inglés.

## Hoja de ruta

1. JMnedict (nombres propios), KANJIDIC2 (lecturas y significados de los kanji) y RADKFILE/KRADFILE (kanji por radicales).
2. Segmentación de texto con MeCab, para poder dividir una línea completa de japonés en palabras y consultarlas.
3. Un servidor MCP que exponga las consultas a asistentes de IA.
4. Frases de ejemplo de Tatoeba.
5. Opcionalmente, el orden de trazos de KanjiVG y, después, una API HTTP o una página web.
