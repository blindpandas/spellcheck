# Corrector ortográfico 2.0.1

Desarrollado por Fawaz Abdul Rahman y Musharraf Omer para NVDA 2026.1 o posterior en Windows de 64 bits.

Selecciona texto y pulsa NVDA+Alt+F7. Usa las flechas izquierda y derecha para revisar errores. Intro o flecha abajo abre las sugerencias. Recorre la lista con las flechas arriba y abajo y pulsa Intro para elegir. Ctrl+Mayús+P deletrea la palabra o sugerencia. Retroceso borra la elección. Escape vuelve a la lista de errores o cancela la revisión.

Puedes ignorar todas las apariciones de una palabra durante la revisión o añadirla al diccionario personal. Ctrl+R aplica las correcciones y guarda palabras. En editores sin sustitución directa, pulsa Ctrl+C y pega el texto manualmente. Copiar sustituye el contenido del portapapeles y no guarda palabras. La sustitución puede cambiar el formato.

En los campos compatibles del navegador, Ctrl+R pide confirmación antes de sustituir el contenido del portapapeles y pegar el texto corregido sin formato. Comprueba el resultado antes de enviarlo.

Para omitir la confirmación, marca «No volver a preguntar en este perfil» y elige «Pegar». Pulsa Escape para volver a la revisión sin pegar. Puedes volver a activar la confirmación en los ajustes del corrector ortográfico de NVDA.

El idioma sigue al teclado de forma predeterminada. Configura idioma y sonidos por perfil en los ajustes de NVDA. NVDA+Alt+Mayús+L permite elegir otro idioma temporalmente. Pulsa de nuevo para volver al perfil. Árabe e inglés están disponibles sin conexión. Los demás diccionarios se descargan de LibreOffice en GitHub con tu permiso. Repite la revisión después de la descarga. El texto se procesa localmente. Los diccionarios personales se guardan en spellcheck_dictionaries en la configuración de NVDA. El corrector anuncia el idioma elegido y avisa al volver al idioma del teclado o del perfil.

## Buscar un idioma

Escribe el nombre o código en la búsqueda. Por ejemplo, eng filtra las variantes del inglés y en-US encuentra el inglés estadounidense. Tras una pausa se anuncian el número de resultados y el primero. Pulsa flecha abajo para entrar en la lista e Intro para elegir. Ctrl+F vuelve a la búsqueda. Escape cancela.

Los diccionarios descargados aparecen primero. Para eliminar una descarga, abre Idioma de revisión en los ajustes del corrector. Selecciona el diccionario, pulsa Tab hasta el botón de eliminación y confirma. La eliminación afecta de inmediato a todos los perfiles y conserva las palabras personales.

## Revisar errores y gestionar palabras personales

El título indica el total de errores del texto seleccionado. El foco empieza en el primero. Pulsa Ctrl+Mayús+S en errores o sugerencias para escuchar la frase original dentro de la selección, hasta 300 caracteres a cada lado. NVDA+Alt+Mayús+S anuncia el idioma actual y su origen sin cambiarlo. El selector de idioma temporal recuerda tu última elección.

En los ajustes del corrector, abre Gestionar diccionario personal y elige el idioma. Escribe parte de la palabra para buscarla o la palabra completa y pulsa Añadir palabra para guardarla. Flecha abajo lleva a la lista y Ctrl+F vuelve a la búsqueda. Pulsa Suprimir en la lista y confirma para borrar una palabra. Los cambios se guardan al instante para todos los perfiles y se aplican en la próxima revisión.

## Asignaciones de idioma del teclado

Al seguir el teclado, cambia al teclado deseado en el editor y pulsa NVDA+Alt+Mayús+K. Pulsa flecha abajo para escuchar la sugerencia o busca un idioma y confirma con Intro. Para quitar la asignación elige Detección automática al principio de la lista. NVDA+Alt+Mayús+S anuncia el idioma activo.

En los ajustes principales del corrector puedes dar preferencia a las distribuciones reconocidas sobre el idioma de entrada. Abre Asignaciones de idioma del teclado para configurar cada teclado por separado. Esta opción viene desactivada. Tienen prioridad el idioma temporal, el idioma fijo del perfil, la asignación y la detección automática, en ese orden. Las asignaciones se guardan en el perfil activo de NVDA sin cambiar los ajustes de Windows.

<!-- Updated for Spellcheck 2.0.1 on 2026-12-29. -->
