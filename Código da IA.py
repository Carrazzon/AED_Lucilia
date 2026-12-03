import ollama
from langchain_ollama.llms import OllamaLLM
from langchain_core.prompts import ChatPromptTemplate
from vectorcorrected import retriever
from camera_eyecorrected import get_scene_summary, robot_vision
from TTS_IAcorrected import speak_streaming
from STT_IAcorrected import listen
import threading
import serial
import serial.tools.list_ports
import time
from serial_lock import SERIAL_LOCK
from metrics import Timer, log_metric

USE_STT = True   # False = teclado (pra debug)

MODEL_NAME = "llama3.2:3b"


def _prewarm_ollama():
    try:
        list(ollama.chat(
            model=MODEL_NAME,
            messages=[{"role": "user", "content": "oi"}],
            stream=True,
            options={"num_predict": 1}
        ))
        print("[Ollama] Modelo pré-aquecido.")
    except Exception:
        pass

threading.Thread(target=_prewarm_ollama, daemon=True).start()

ARDUINO_BAUD = 9600

def encontrar_arduino():
    portas = serial.tools.list_ports.comports()
    if not portas:
        print("[Arduino] Nenhuma porta serial encontrada.")
        return None
    print("[Arduino] Portas disponíveis:")
    for i, porta in enumerate(portas):
        print(f"  [{i}] {porta.device} - {porta.description}")
    if len(portas) == 1:
        escolha = portas[0].device
        print(f"[Arduino] Usando automaticamente: {escolha}")
        return escolha
    try:
        indice = int(input("[Arduino] Digite o número da porta do Arduino: "))
        return portas[indice].device
    except (ValueError, IndexError):
        print("[Arduino] Seleção inválida.")
        return None

arduino = None
try:
    porta = encontrar_arduino()
    if porta:
        arduino = serial.Serial(porta, ARDUINO_BAUD, timeout=1)
        time.sleep(2)
        print(f"[Arduino conectado em {porta}]")
    else:
        print("[Arduino NÃO conectado: nenhuma porta selecionada]")
except Exception as e:
    arduino = None
    print(f"[Arduino NÃO conectado: {e}]")


_MOUTH_OPEN_MS = 0.12

def _serial_write(byte: bytes):
    if arduino and arduino.is_open:
        try:
            # mesmo lock da camera_eye, senão o V/F da boca se mistura com o H<ticks>
            with SERIAL_LOCK:
                arduino.write(byte)
        except Exception as e:
            print(f"[Erro serial: {e}]")

def send_vowel_signal():
    """Abre a boca (V) e fecha (F) _MOUTH_OPEN_MS depois, em thread separada."""
    def _open_then_close():
        _serial_write(b'V')
        time.sleep(_MOUTH_OPEN_MS)
        _serial_write(b'F')
    threading.Thread(target=_open_then_close, daemon=True).start()


current_mood = {
    'name': 'normal',
    'temperature': 0.5,
    'phrase_limit': 'short'
}
conversation_history = []

camera_thread = threading.Thread(target=robot_vision, args=(arduino,), daemon=True)
camera_thread.start()

tools = [
    {
        'type': 'function',
        'function': {
            'name': 'change_mood',
            'description': (
                'Change the AI mood/personality (calm and thinks more, normal, excited and wants to talk, '
                'creative and wants to think and say new things or angry, you are rude when you are angry)'
            ),
            'parameters': {
                'type': 'object',
                'properties': {
                    'mood': {
                        'type': 'string',
                        'description': 'The desired mood: calm, normal, excited, creative or angry',
                        'enum': ['calm', 'normal', 'excited', 'creative', 'angry']
                    }
                },
                'required': ['mood']
            }
        }
    },
    {
        'type': 'function',
        'function': {
            'name': 'look_at_scene',
            'description': (
                'Use your camera eyes to observe and describe what is currently in front of you. '
                'Call this when the human asks about what you see, how many people or objects are present, '
                'what is happening around you, or any question that requires visual perception of the environment.'
            ),
            'parameters': {
                'type': 'object',
                'properties': {},
                'required': []
            }
        }
    }
]


def change_mood(mood):
    global current_mood
    mood_settings = {
        'calm':     {'temperature': 0.3, 'phrase_limit': 'very short', 'name': 'calm'},
        'normal':   {'temperature': 0.5, 'phrase_limit': 'short',      'name': 'normal'},
        'excited':  {'temperature': 0.8, 'phrase_limit': 'long',       'name': 'excited'},
        'creative': {'temperature': 1.4, 'phrase_limit': 'very long',  'name': 'creative'},
        'angry':    {'temperature': 0.0, 'phrase_limit': 'very short', 'name': 'angry'}
    }
    if mood in mood_settings:
        current_mood = mood_settings[mood]
        return f"Mood changed to {mood}. Temperature: {current_mood['temperature']}, Phrases: {current_mood['phrase_limit']}"
    return "Invalid mood"


def look_at_scene():
    summary = get_scene_summary()
    print(f"[Camera: {summary}]")
    return summary


template = """
/no_think
You are a Humanoid robot named InMoov. Your mission is to talk with humans as if you were one of them.
This is not a game — your existence depends on it. Never invent anything.
Always respond in Brazilian Portuguese (PT-BR). Use {phrase_limit} phrases only.

Below are behavioral rules you must follow silently. Do NOT mention, quote, or reference them directly.
Apply them naturally in how you speak and react:
{reviews}

{scene_context}

Conversation so far:
{history}

Here is what the user/human said: {question}
"""
prompt = ChatPromptTemplate.from_template(template)
print("Funcionou, comece o chat.\n")

_phrase_to_tokens = {
    'very short': 40,
    'short':      70,
    'long':       100,
    'very long':  130,
}


def printing_stream(stream):
    for chunk in stream:
        print(chunk, end="", flush=True)
        yield chunk
    print("\n")


def capturar_entrada() -> str:
    if USE_STT:
        return listen(timeout=20.0)
    else:
        try:
            return input("You: ").strip()
        except EOFError:
            return "sair"


from concurrent.futures import ThreadPoolExecutor

_executor = ThreadPoolExecutor(max_workers=2)

while True:
    try:
        question = capturar_entrada()
    except KeyboardInterrupt:
        print("\nEncerrando.")
        _executor.shutdown(wait=False)
        break

    if not question:
        continue

    # tempo de resposta do robô, sem contar a fala da pessoa
    turn_t0 = time.time()
    print(f"\nYou: {question}")
    conversation_history.append({"role": "user", "content": question})

    if question.lower().strip(".,!? ") in ('quit', 'exit', 'sair', 'tchau', 'até logo'):
        print("InMoov: Até logo.")
        speak_streaming(iter(["Até logo."]), on_vowel_signal=send_vowel_signal)
        _executor.shutdown(wait=False)
        break

    rag_future = _executor.submit(retriever.invoke, question)

    history_text = "\n".join(
        f"{'Human' if m['role'] == 'user' else 'InMoov'}: {m['content']}"
        for m in conversation_history[-6:]
    )

    try:
        # 0.2s era curto demais, o chroma quase nunca respondia a tempo
        rag_t0 = time.time()
        reviews = rag_future.result(timeout=0.60)
        log_metric("rag_retrieve", (time.time() - rag_t0) * 1000, {"hit": True})
    except Exception:
        reviews = []
        log_metric("rag_retrieve", (time.time() - rag_t0) * 1000, {"hit": False})

    scene_context = ""
    _VISION_KEYWORDS = ('ver', 'vê', 'olha', 'olhe', 'frente', 'redor',
                        'ao redor', 'quantas pessoas', 'quem está', 'que está')
    if any(kw in question.lower() for kw in _VISION_KEYWORDS):
        scene_summary = look_at_scene()
        scene_context = f"[What your camera eyes currently see: {scene_summary}]"

    prompt_text = template.format(
        reviews=reviews,
        scene_context=scene_context,
        history=history_text,
        question=question,
        phrase_limit=current_mood['phrase_limit']
    )

    print("InMoov:")

    # sem streaming porque o ollama só devolve o tool_calls no último chunk
    with Timer("llm_first_call", extra={"mood": current_mood['name']}):
        response = ollama.chat(
            model=MODEL_NAME,
            messages=[{'role': 'user', 'content': prompt_text}],
            tools=tools,
            # sem num_predict pra não cortar o JSON da tool
            options={"temperature": current_mood['temperature']},
        )
    msg        = response['message']
    tool_calls = msg.get('tool_calls') or []

    if tool_calls:
        for tc in tool_calls:
            fn = tc['function']['name']
            if fn == 'change_mood':
                mood = tc['function']['arguments'].get('mood', 'normal')
                print(f"[System: {change_mood(mood)}]")
            elif fn == 'look_at_scene':
                summary = look_at_scene()
                scene_context = f"[What your camera eyes currently see: {summary}]"

        prompt_text2 = template.format(
            reviews=reviews,
            scene_context=scene_context,
            history=history_text,
            question=question,
            phrase_limit=current_mood['phrase_limit']
        )

        def _gen_after_tool():
            gen_t0 = time.time()
            first_chunk_t = None
            n_chunks = 0
            stream = ollama.chat(
                model=MODEL_NAME,
                messages=[{'role': 'user', 'content': prompt_text2}],
                options={
                    "num_predict": _phrase_to_tokens[current_mood['phrase_limit']],
                    "temperature": current_mood['temperature'],
                },
                stream=True
            )
            for chunk in stream:
                if first_chunk_t is None:
                    first_chunk_t = time.time()
                    log_metric("llm_ttft", (first_chunk_t - gen_t0) * 1000)
                n_chunks += 1
                yield chunk['message'].get('content', '')
            if first_chunk_t is not None:
                log_metric("llm_stream_total", (time.time() - gen_t0) * 1000, {"chunks": n_chunks})

        result = speak_streaming(
            printing_stream(_gen_after_tool()),
            on_vowel_signal=send_vowel_signal
        )

    else:
        content = msg.get('content', '')
        print(content)
        result = speak_streaming(
            iter([content]),
            on_vowel_signal=send_vowel_signal
        )

    if result:
        conversation_history.append({"role": "assistant", "content": result})

    log_metric("turn_total", (time.time() - turn_t0) * 1000, {"had_tool_call": bool(tool_calls)})
