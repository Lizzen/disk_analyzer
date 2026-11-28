.pragma library

// Documentación integrada (Ajustes › Documentación). Basada en la de la
// versión web de DEV y adaptada a la interfaz nativa.
var GUIDES = [
    {
        id: "usage",
        title: "Cómo usar la aplicación",
        subtitle: "Qué hace cada sección y cómo moverte con el teclado",
        sections: [
            { heading: "Analizar una unidad",
              body: "Pulsa una unidad en la barra superior (C:, D:…) o «Analizar». Las cifras, el mapa y la lista se rellenan mientras se analiza. «Detener» lo para y conserva lo encontrado; F5 vuelve a analizar." },
            { heading: "Mapa y lista de archivos",
              body: "Cada punto del mapa es un trozo fijo del disco, coloreado por tipo de archivo. Pasa el ratón para ver el detalle y pulsa una categoría (en el mapa o en la leyenda) para filtrar la lista. «Ocultar mapa» lo reduce a una barra. En la lista: ↑↓ para moverte, Espacio para marcar, Intro para abrir la carpeta y Supr para mandar a la papelera. Clic derecho (o la tecla Menú) abre las opciones del archivo: abrir ubicación, preguntar a la IA, copiar la ruta, ver los archivos de su carpeta, filtrar por su tipo, papelera o eliminar para siempre (Mayús+Supr). Si el archivo está marcado, la papelera y el borrado se aplican a todos los marcados." },
            { heading: "Carpetas",
              body: "Navega por niveles viendo cuánto ocupa cada subcarpeta. Intro o doble clic entra; Retroceso o ← sube. Desde cada carpeta puedes ver solo sus archivos, abrirla en el Explorador o mandarla a la papelera." },
            { heading: "Duplicados",
              body: "Agrupa archivos de más de 1 MB con el mismo nombre y tamaño. «Comprobar contenido» compara los archivos de verdad; «Marcar copias sobrantes» deja la primera y marca el resto. Los archivos de programas y de AppData se ocultan: borrarlos rompería aplicaciones." },
            { heading: "Limpieza",
              body: "Temporales de Windows y cachés de navegadores (se borran de forma permanente; lo que esté en uso se deja) y dependencias de proyectos como node_modules o venv, que se pueden volver a generar (van a la papelera)." },
            { heading: "Riesgos",
              body: "Avisos tras cada análisis: ejecutables en carpetas temporales, archivos grandes sin extensión, carpetas que crecen demasiado y duplicados. «Preguntar al asistente» le pasa el aviso completo." },
            { heading: "Sistema",
              body: "Procesador, memoria, gráficas, discos físicos y procesos. El uso de CPU y RAM se actualiza cada 2 segundos mientras la sección está abierta." },
            { heading: "Asistente de IA",
              body: "Ctrl+K abre el chat. Conoce el último análisis: carpetas y archivos más grandes, categorías y duplicados (rutas y tamaños, nunca el contenido de tus archivos). Arriba eliges proveedor y modelo. Pasa el ratón por una pregunta para editarla o reenviarla (↑ con la caja vacía edita la última); bajo cada respuesta puedes regenerarla. Al editar, lo que venía después se sustituye." },
            { heading: "Paneles y temas",
              body: "Ctrl+B pliega el menú lateral y Ctrl+J el panel derecho. El tema se cambia en Ajustes › Apariencia. F1 muestra todos los atajos." }
        ]
    },
    {
        id: "keys",
        title: "Configurar claves de API",
        subtitle: "Cómo conseguir una clave para cada proveedor de IA",
        sections: [
            { heading: "Google Gemini",
              body: "Entra en aistudio.google.com, pulsa «Get API key» y luego «Create API key». Copia la clave (empieza por AIza…) y pégala en Ajustes › Asistente de IA › Google Gemini. Tiene uso gratuito.",
              link: "https://aistudio.google.com/app/apikey", linkLabel: "aistudio.google.com" },
            { heading: "Claude",
              body: "En platform.claude.com ve a «API Keys» y pulsa «Create Key». La clave empieza por sk-ant-…",
              link: "https://platform.claude.com/settings/keys", linkLabel: "platform.claude.com" },
            { heading: "Groq",
              body: "En console.groq.com ve a «API Keys» y pulsa «Create API Key». La clave empieza por gsk_…",
              link: "https://console.groq.com/keys", linkLabel: "console.groq.com" },
            { heading: "Ollama (en tu equipo, sin clave)",
              body: "Instala Ollama y ejecuta «ollama pull llama3.2» en una terminal. En el chat, abre el selector de modelo y pulsa «Buscar modelos en el servidor local».",
              link: "https://ollama.com/download", linkLabel: "ollama.com/download" },
            { heading: "LM Studio (en tu equipo, sin clave)",
              body: "Carga un modelo en LM Studio y activa el servidor local (puerto 1234). «Automático» usa el modelo que tengas cargado.",
              link: "https://lmstudio.ai/", linkLabel: "lmstudio.ai" },
            { heading: "llama.cpp (en tu equipo, sin clave)",
              body: "Arranca «llama-server -m modelo.gguf». Por defecto escucha en http://127.0.0.1:9931 (la app también prueba el antiguo 8080); si usas otra dirección, cámbiala en su proveedor. Si lo lanzaste con --api-key, define la variable de entorno LLAMACPP_API_KEY.",
              link: "https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md", linkLabel: "llama.cpp server" },
            { heading: "¿Dónde se guardan?",
              body: "Las claves, en el Administrador de credenciales de Windows. Los modelos y el resto de ajustes del asistente, en %APPDATA%\\DiskAnalyzer\\settings.json (compartido con la versión web)." }
        ]
    }
];
