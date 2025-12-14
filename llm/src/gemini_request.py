#!/usr/bin/env python3
"""
Adaptação do gpt_request.py para usar Google Gemini API
"""
import argparse
import json
import os
import re
import sqlite3
import time
import sys
from typing import Dict, List, Tuple

# Carrega variáveis de ambiente do arquivo .env
try:
    from dotenv import load_dotenv
    # Carrega .env do diretório llm/
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    env_path = os.path.join(base_dir, '.env')
    if os.path.exists(env_path):
        load_dotenv(env_path)
    else:
        load_dotenv()
except ImportError:
    # Se python-dotenv não estiver instalado, continua sem ele
    pass

# Verifica dependências antes de importar
# Tenta primeiro a biblioteca oficial google-genai
try:
    from google import genai
    from google.genai import types
    USE_NEW_SDK = True
except ImportError:
    USE_NEW_SDK = False
    # Fallback para biblioteca antiga
    try:
        import google.generativeai as genai_old
        genai = genai_old
    except ImportError:
        print("=" * 70)
        print("ERRO: google-genai ou google-generativeai não está instalado!")
        print("=" * 70)
        print("\nPara instalar a biblioteca oficial (recomendado), execute:")
        print("  python -m pip install google-genai")
        print("\nOU para a biblioteca antiga:")
        print("  python -m pip install google-generativeai")
        print("\nOu execute o script: INSTALAR_AGORA.bat")
        print("=" * 70)
        sys.exit(1)

try:
    from tqdm import tqdm
except ImportError:
    print("AVISO: tqdm não está instalado. Instalando...")
    import subprocess
    subprocess.check_call([sys.executable, '-m', 'pip', 'install', 'tqdm'])
    from tqdm import tqdm


def new_directory(path):  
    if not os.path.exists(path):  
        os.makedirs(path)  


def get_db_schemas(bench_root: str, db_name: str) -> Dict[str, str]:
    """
    Read an sqlite file, and return the CREATE commands for each of the tables in the database.
    """ 
    # Compatibilidade com Windows - usa os.path.join
    asdf = 'database' if bench_root == 'spider' else 'databases'
    db_path = os.path.join(bench_root, asdf, db_name, f'{db_name}.sqlite')
    # Converte para formato URI para compatibilidade
    db_path_uri = db_path.replace('\\', '/')
    with sqlite3.connect(db_path_uri) as conn:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table';")
        tables = cursor.fetchall()
        schemas = {}
        for table in tables:
            cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='{}';".format(table[0]))
            schemas[table[0]] = cursor.fetchone()[0]
        return schemas


def nice_look_table(column_names: list, values: list):
    rows = []
    # Determine the maximum width of each column
    widths = [max(len(str(value[i])) for value in values + [column_names]) for i in range(len(column_names))]

    # Print the column names
    header = ''.join(f'{column.rjust(width)} ' for column, width in zip(column_names, widths))
    # Print the values
    for value in values:
        row = ''.join(f'{str(v).rjust(width)} ' for v, width in zip(value, widths))
        rows.append(row)
    rows = "\n".join(rows)
    final_output = header + '\n' + rows
    return final_output


def generate_schema_prompt(db_path, num_rows=None):
    """
    Extract CREATE DDLs and optionally sample rows from database
    """
    full_schema_prompt_list = []
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    schemas = {}
    for table in tables:
        if table[0] == 'sqlite_sequence':
            continue
        cursor.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='{}';".format(table[0]))
        create_prompt = cursor.fetchone()[0]
        schemas[table[0]] = create_prompt
        if num_rows:
            cur_table = table[0]
            if cur_table in ['order', 'by', 'group']:
                cur_table = "`{}`".format(cur_table)

            cursor.execute("SELECT * FROM {} LIMIT {}".format(cur_table, num_rows))
            column_names = [description[0] for description in cursor.description]
            values = cursor.fetchall()
            rows_prompt = nice_look_table(column_names=column_names, values=values)
            verbose_prompt = "/* \n {} example rows: \n SELECT * FROM {} LIMIT {}; \n {} \n */".format(num_rows, cur_table, num_rows, rows_prompt)
            schemas[table[0]] = "{} \n {}".format(create_prompt, verbose_prompt)

    for k, v in schemas.items():
        full_schema_prompt_list.append(v)

    schema_prompt = "\n\n".join(full_schema_prompt_list)
    conn.close()
    return schema_prompt


def generate_comment_prompt(question, knowledge=None):
    """Gera prompt de comentários no formato solicitado"""
    # Adiciona instrução para evitar bloqueios de segurança
    header = "You are a SQL query generator for academic research. Generate a SQL query to answer the given question using the provided database schema.\n\nDatabase Schema:"
    question_prompt = "\n\nQuestion: {}".format(question)
    
    if knowledge:
        knowledge_prompt = "\n\n\nExternal Knowledge: {}".format(knowledge)
        footer = "\n\n\n\nGenerate a valid SQLite query that answers the question. Return only the SQL query without any explanation. Don't include any comments or additional text or markdown formatting. This is a technical database query task."
        result_prompt = question_prompt + knowledge_prompt + footer
    else:
        footer = "\n\n\n\nGenerate a valid SQLite query that answers the question. Return only the SQL query without any explanation. Don't include any comments or additional text or markdown formatting. This is a technical database query task."
        result_prompt = question_prompt + footer

    return header, result_prompt


def generate_combined_prompts_one(db_path, question, knowledge=None):
    schema_prompt = generate_schema_prompt(db_path, num_rows=None)
    header, comment_prompt = generate_comment_prompt(question, knowledge)
    combined_prompts = header + '\n\n' + schema_prompt + comment_prompt
    return combined_prompts


def connect_gemini(api_key: str, model_name: str, prompt: str, max_tokens: int = 12000, temperature: float = 0):
    """
    Conecta com Gemini API usando a biblioteca oficial google-genai
    Suporta todos os modelos do Gemini (pro, flash, 1.5, 2.0, 2.5, 3.0, etc.)
    Implementa retry manual e trata erros de segurança
    """
    max_tries = 5
    delay = 10
    
    for tentativa in range(max_tries):
        try:
            # Usa a biblioteca oficial google-genai se disponível
            if USE_NEW_SDK:
                # Cria cliente usando a biblioteca oficial
                client = genai.Client(api_key=api_key)
                
                # Prepara safety settings usando tipos oficiais
                safety_settings_list = []
                try:
                    # Tenta criar safety settings usando tipos oficiais
                    safety_settings_list = [
                        types.SafetySetting(
                            category=types.HarmCategory.HARM_CATEGORY_HARASSMENT,
                            threshold=types.HarmBlockThreshold.BLOCK_NONE
                        ),
                        types.SafetySetting(
                            category=types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                            threshold=types.HarmBlockThreshold.BLOCK_NONE
                        ),
                        types.SafetySetting(
                            category=types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                            threshold=types.HarmBlockThreshold.BLOCK_NONE
                        ),
                        types.SafetySetting(
                            category=types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                            threshold=types.HarmBlockThreshold.BLOCK_NONE
                        ),
                    ]
                except (AttributeError, TypeError) as safety_error:
                    # Se não conseguir usar tipos oficiais, tenta sem safety settings
                    print(f"⚠️  Aviso: Não foi possível configurar safety_settings: {safety_error}")
                    pass
                
                # Prepara configuração de geração usando tipos oficiais
                try:
                    if safety_settings_list:
                        config = types.GenerateContentConfig(
                            temperature=temperature,
                            max_output_tokens=max_tokens,
                            safety_settings=safety_settings_list
                        )
                    else:
                        config = types.GenerateContentConfig(
                            temperature=temperature,
                            max_output_tokens=max_tokens
                        )
                except TypeError as config_error:
                    # Fallback: cria config sem safety_settings se não suportado
                    print(f"⚠️  Aviso: Erro ao criar config com safety_settings: {config_error}")
                    config = types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=max_tokens
                    )
                
                # Gera conteúdo usando a API oficial
                # Trata erros de modelo não encontrado
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config
                    )
                except Exception as api_error:
                    error_msg = str(api_error)
                    # Verifica se é erro de modelo não encontrado
                    if "404" in error_msg or "not found" in error_msg.lower() or "invalid" in error_msg.lower() or "model" in error_msg.lower():
                        print(f"\n❌ ERRO: Modelo '{model_name}' não encontrado ou inválido!")
                        print(f"   Erro: {error_msg}")
                        print(f"\n   Modelos disponíveis podem ser:")
                        print(f"   - gemini-pro")
                        print(f"   - gemini-1.5-pro")
                        print(f"   - gemini-1.5-flash")
                        print(f"   - gemini-2.0-flash-exp")
                        print(f"   - gemini-2.5-flash-lite")
                        print(f"   - gemini-2.5-pro")
                        print(f"   - gemini-3-pro-preview")
                        print(f"\n   Verifique a documentação oficial: https://ai.google.dev/models/gemini")
                        raise Exception(f"Modelo '{model_name}' inválido ou não disponível. Erro: {error_msg}")
                    else:
                        # Outro erro, propaga
                        raise
                
            else:
                # Fallback para biblioteca antiga (google-generativeai)
                genai.configure(api_key=api_key)
                model = genai.GenerativeModel(model_name)
                
                # Configurações de geração
                generation_config = {
                    "temperature": temperature,
                    "max_output_tokens": max_tokens,
                }
                
                # Tenta configurar safety settings
                safety_settings = None
                try:
                    from google.generativeai.types import HarmCategory, HarmBlockThreshold
                    safety_settings = [
                        {
                            "category": HarmCategory.HARM_CATEGORY_HARASSMENT,
                            "threshold": HarmBlockThreshold.BLOCK_NONE
                        },
                        {
                            "category": HarmCategory.HARM_CATEGORY_HATE_SPEECH,
                            "threshold": HarmBlockThreshold.BLOCK_NONE
                        },
                        {
                            "category": HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
                            "threshold": HarmBlockThreshold.BLOCK_NONE
                        },
                        {
                            "category": HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
                            "threshold": HarmBlockThreshold.BLOCK_NONE
                        },
                    ]
                except (ImportError, AttributeError):
                    pass
                
                if safety_settings:
                    response = model.generate_content(
                        prompt,
                        generation_config=generation_config,
                        safety_settings=safety_settings
                    )
                else:
                    response = model.generate_content(
                        prompt,
                        generation_config=generation_config
                    )
            
            # Verifica finish_reason antes de acessar texto
            # A biblioteca oficial usa estrutura diferente
            if hasattr(response, 'candidates') and response.candidates:
                candidate = response.candidates[0]
                finish_reason = candidate.finish_reason
                
                # finish_reason pode ser enum ou número
                # finish_reason 2 = SAFETY (bloqueado por segurança)
                finish_reason_value = finish_reason.value if hasattr(finish_reason, 'value') else finish_reason
                finish_reason_str = str(finish_reason)
                
                if finish_reason_value == 2 or finish_reason_str == "SAFETY" or "SAFETY" in finish_reason_str:
                    # Tenta acessar o texto mesmo assim (às vezes há texto apesar do bloqueio)
                    try:
                        if hasattr(candidate, 'content') and candidate.content:
                            if hasattr(candidate.content, 'parts') and candidate.content.parts:
                                for part in candidate.content.parts:
                                    if hasattr(part, 'text') and part.text is not None:
                                        result = part.text.strip()
                                        if result:
                                            print(f"⚠️  Aviso: Resposta tinha finish_reason=SAFETY mas texto foi recuperado")
                                            return result
                    except (AttributeError, TypeError, IndexError):
                        pass
                    
                    # Tenta verificar se há safety_ratings que podem ajudar
                    try:
                        if hasattr(candidate, 'safety_ratings'):
                            ratings = candidate.safety_ratings
                            print(f"⚠️  Safety ratings: {ratings}")
                    except:
                        pass
                    
                    # Se não conseguiu texto, tenta novamente
                    raise Exception(f"Resposta bloqueada por segurança (finish_reason=SAFETY). Tentando novamente...")
                
                # Outros finish_reasons problemáticos
                if finish_reason_value == 3 or finish_reason_str == "RECITATION" or "RECITATION" in finish_reason_str:
                    raise Exception(f"Resposta bloqueada por recitação (finish_reason=RECITATION). Tentando novamente...")
            
            # Tenta acessar texto normalmente
            # A biblioteca oficial usa response.text diretamente
            result = None
            
            try:
                if hasattr(response, 'text') and response.text is not None:
                    result = response.text.strip()
                    if result:
                        return result
            except (AttributeError, TypeError):
                pass
            
            # Tenta acessar via candidates se response.text não funcionou ou é None
            if not result and hasattr(response, 'candidates') and response.candidates and len(response.candidates) > 0:
                candidate = response.candidates[0]
                try:
                    if hasattr(candidate, 'content') and candidate.content:
                        if hasattr(candidate.content, 'parts') and candidate.content.parts:
                            for part in candidate.content.parts:
                                if hasattr(part, 'text') and part.text is not None:
                                    text_content = part.text.strip()
                                    if text_content:
                                        result = text_content
                                        break
                except (AttributeError, TypeError, IndexError):
                    pass
            
            # Se conseguiu texto mesmo com MAX_TOKENS, retorna (pode estar incompleto mas é melhor que nada)
            if result:
                # Verifica se foi MAX_TOKENS e avisa
                if hasattr(response, 'candidates') and response.candidates:
                    candidate = response.candidates[0]
                    if hasattr(candidate, 'finish_reason'):
                        finish_reason_str = str(candidate.finish_reason)
                        if "MAX_TOKENS" in finish_reason_str:
                            print(f"⚠️  Aviso: Resposta atingiu MAX_TOKENS (pode estar incompleta), mas texto foi recuperado")
                return result
            
            # Se não conseguiu texto de nenhuma forma, tenta diagnosticar antes de falhar
            # Adiciona debug detalhado para entender o problema
            debug_info = []
            if hasattr(response, 'candidates') and response.candidates:
                candidate = response.candidates[0]
                debug_info.append(f"  Candidate encontrado: {candidate}")
                debug_info.append(f"  Finish reason: {getattr(candidate, 'finish_reason', 'N/A')}")
                
                if hasattr(candidate, 'content'):
                    content = candidate.content
                    debug_info.append(f"  Content type: {type(content)}")
                    debug_info.append(f"  Content: {content}")
                    
                    # Tenta acessar parts de múltiplas formas
                    parts = None
                    if hasattr(content, 'parts'):
                        parts = content.parts
                    elif hasattr(content, '__dict__'):
                        # Tenta acessar via __dict__
                        content_dict = content.__dict__
                        if 'parts' in content_dict:
                            parts = content_dict['parts']
                    
                    debug_info.append(f"  Parts: {parts}")
                    if parts:
                        for i, part in enumerate(parts):
                            debug_info.append(f"    Part {i} type: {type(part)}")
                            debug_info.append(f"    Part {i}: {part}")
                            
                            # Tenta acessar text de múltiplas formas
                            text_value = None
                            if hasattr(part, 'text'):
                                text_value = part.text
                            elif hasattr(part, '__dict__'):
                                part_dict = part.__dict__
                                if 'text' in part_dict:
                                    text_value = part_dict['text']
                            
                            if text_value:
                                debug_info.append(f"    Part {i} text: {text_value}")
                                # Se encontrou texto, tenta usar
                                if not result and text_value:
                                    result = str(text_value).strip()
                                    if result:
                                        print(f"⚠️  Texto recuperado via debug (MAX_TOKENS)")
                                        return result
            
            # Se tem finish_reason MAX_TOKENS mas não conseguiu texto, pode ser problema de acesso
            finish_reason_str = ""
            if hasattr(response, 'candidates') and response.candidates:
                candidate = response.candidates[0]
                if hasattr(candidate, 'finish_reason'):
                    finish_reason_str = str(candidate.finish_reason)
            
            # Se for MAX_TOKENS, tenta uma última vez com método mais agressivo
            if "MAX_TOKENS" in finish_reason_str:
                try:
                    # Tenta acessar diretamente via __dict__ ou atributos privados
                    if hasattr(response, 'candidates') and response.candidates:
                        candidate = response.candidates[0]
                        # Tenta serializar para JSON e extrair texto
                        import json
                        try:
                            candidate_dict = candidate.__dict__ if hasattr(candidate, '__dict__') else {}
                            if 'content' in candidate_dict:
                                content_dict = candidate_dict['content']
                                if isinstance(content_dict, dict) and 'parts' in content_dict:
                                    for part in content_dict['parts']:
                                        if isinstance(part, dict) and 'text' in part:
                                            text_content = part['text']
                                            if text_content:
                                                print(f"⚠️  Aviso: Texto recuperado via método alternativo (MAX_TOKENS)")
                                                return text_content.strip()
                        except Exception:
                            pass
                except Exception:
                    pass
            
            # Se chegou aqui, realmente não conseguiu texto
            error_msg_debug = "Resposta vazia do Gemini (texto não disponível)"
            if debug_info:
                error_msg_debug += "\n" + "\n".join(debug_info[:5])  # Limita a 5 linhas de debug
            
            raise Exception(error_msg_debug)
            
        except Exception as e:
            error_msg = str(e)
            
            # Se for erro de segurança e não for última tentativa, tenta novamente
            if "finish_reason=2" in error_msg or "bloqueada por segurança" in error_msg or "SAFETY" in error_msg:
                if tentativa < max_tries - 1:
                    print(f"Tentativa {tentativa + 1}/{max_tries} bloqueada por segurança")
                    print(f"  Isso pode acontecer se o prompt contém palavras sensíveis ou padrões suspeitos.")
                    print(f"  Esperando {delay} segundos antes de tentar novamente...")
                    time.sleep(delay)
                    continue
                else:
                    # Última tentativa falhou - dá dicas ao usuário
                    print(f"\n⚠️  ATENÇÃO: Todas as {max_tries} tentativas foram bloqueadas por segurança.")
                    print(f"  Possíveis soluções:")
                    print(f"  1. Tente usar um modelo diferente (ex: gemini-1.5-pro)")
                    print(f"  2. Verifique se sua API key tem permissões adequadas")
                    print(f"  3. Algumas questões podem conter palavras que o Gemini considera sensíveis")
                    print(f"  4. Tente executar novamente mais tarde (pode ser temporário)")
            
            # Para outros erros (incluindo resposta vazia)
            if tentativa < max_tries - 1:
                print(f"Tentativa {tentativa + 1}/{max_tries} falhou: {error_msg[:200]}")  # Limita tamanho
                if "vazia" in error_msg.lower() or "texto não disponível" in error_msg.lower():
                    print(f"  Possíveis causas:")
                    print(f"  - Resposta atingiu MAX_TOKENS sem texto recuperável")
                    print(f"  - Estrutura de resposta diferente do esperado")
                    print(f"  - Problema temporário da API")
                print(f"Esperando {delay} segundos antes de tentar novamente...")
                time.sleep(delay)
            else:
                # Última tentativa falhou - mostra mais informações
                print(f"\n❌ Todas as {max_tries} tentativas falharam")
                if "vazia" in error_msg.lower() or "texto não disponível" in error_msg.lower():
                    print(f"\n💡 Dicas para resolver resposta vazia:")
                    print(f"  1. Verifique se o modelo está disponível: {model_name}")
                    print(f"  2. Tente usar outro modelo (gemini-1.5-pro, gemini-2.5-pro)")
                    print(f"  3. Verifique se sua API key tem acesso ao modelo")
                    print(f"  4. O prompt pode ser muito complexo - tente simplificar")
                raise Exception(f"Erro ao conectar com Gemini após {max_tries} tentativas: {error_msg[:300]}")
    
    # Nunca deve chegar aqui, mas por segurança:
    raise Exception("Erro ao conectar com Gemini: todas as tentativas falharam")


def collect_response_from_gemini(db_path_list, question_list, api_key, model_name, knowledge_list=None, output_path=None, save_iteratively=False, start_idx_offset=0):
    '''
    Coleta respostas do Gemini para lista de perguntas
    :param db_path_list: lista de caminhos para bancos de dados
    :param question_list: lista de perguntas
    :param api_key: chave API do Gemini
    :param model_name: nome do modelo Gemini (ex: 'gemini-pro', 'gemini-1.5-pro')
    :param knowledge_list: lista opcional de knowledge/evidence
    :param output_path: caminho opcional para salvar resultados iterativamente
    :param save_iteratively: se True, salva resultados após cada pergunta processada
    :param start_idx_offset: offset para índices no JSON (para manter índices originais do dataset)
    :return: lista de respostas SQL
    '''
    responses_dict = {}
    response_list = []
    
    # Se output_path fornecido e arquivo já existe, carrega resultados existentes (permite retomar processamento)
    if output_path and os.path.exists(output_path):
        try:
            with open(output_path, 'r', encoding='utf-8') as f:
                existing_data = json.load(f)
                # Converte chaves para string para consistência (JSON sempre salva chaves numéricas como string)
                responses_dict = {str(k): v for k, v in existing_data.items()}
                # Calcula o máximo índice existente para continuar de onde parou
                max_existing_idx = max([int(k) for k in responses_dict.keys() if str(k).isdigit()], default=-1)
                print(f"✓ Carregados {len(responses_dict)} resultados existentes de {output_path}")
                print(f"✓ Maior índice encontrado: {max_existing_idx}")
                print(f"✓ Continuando a partir do índice {start_idx_offset} (offset aplicado)")
        except Exception as e:
            print(f"⚠️  Aviso: Não foi possível carregar resultados existentes: {e}")
            responses_dict = {}
            max_existing_idx = -1
    else:
        max_existing_idx = -1
    
    for i, question in tqdm(enumerate(question_list), total=len(question_list)):
        original_idx = start_idx_offset + i
        
        # Verifica se já existe resultado para este índice (permite retomar processamento)
        if str(original_idx) in responses_dict:
            existing_data = responses_dict[str(original_idx)]
            # Compatibilidade: se for string (formato antigo), converte para objeto
            if isinstance(existing_data, str):
                existing_sql = existing_data
            else:
                existing_sql = existing_data.get('sql', '')
            print(f'--------------------- pulando questão {i} (índice {original_idx} já processado) ---------------------')
            response_list.append(existing_sql)
            continue
        
        print('--------------------- processing {}th question (índice original: {}) ---------------------'.format(i, original_idx))
        print('the question is: {}'.format(question))
        
        if knowledge_list:
            cur_prompt = generate_combined_prompts_one(db_path=db_path_list[i], question=question, knowledge=knowledge_list[i])
        else:
            cur_prompt = generate_combined_prompts_one(db_path=db_path_list[i], question=question)
        
        try:
            plain_result = connect_gemini(
                api_key=api_key,
                model_name=model_name,
                prompt=cur_prompt,
                max_tokens=8192,  # Aumentado para suportar modelos que usam tokens para "thoughts" (Gemini 2.5 Pro pode usar muitos tokens)
                temperature=0
            )
            
            # Processa resultado
            sql = plain_result.strip()
            
            # Remove markdown code blocks (```sql ... ```)
            sql = re.sub(r'^SELECT\s*["\']?\s*```\s*sql\s*', 'SELECT ', sql, flags=re.IGNORECASE)
            sql = re.sub(r'^SELECT\s*["\']?\s*```\s*', 'SELECT ', sql, flags=re.IGNORECASE)
            sql = re.sub(r'^["\']?\s*```\s*sql\s*', '', sql, flags=re.IGNORECASE)
            sql = re.sub(r'^["\']?\s*```\s*', '', sql, flags=re.IGNORECASE)
            sql = re.sub(r'```\s*;?\s*$', '', sql, flags=re.IGNORECASE)
            sql = re.sub(r'```\s*$', '', sql, flags=re.IGNORECASE)
            sql = re.sub(r'^["\']\s*sql\s*/', '', sql, flags=re.IGNORECASE)
            sql = sql.strip()
            
            # Remove "SELECT " se já estiver no início (o prompt já termina com "SELECT ")
            if sql.upper().startswith('SELECT '):
                pass  # Mantém como está
            elif sql.upper().startswith('SELECT'):
                sql = 'SELECT ' + sql[6:].strip()
            elif not sql.upper().startswith('SELECT'):
                sql = 'SELECT ' + sql
            
            # Remove stop sequences se presentes
            stop_sequences = ['--', '\n\n', ';', '#']
            for stop in stop_sequences:
                if stop in sql:
                    sql = sql.split(stop)[0].strip()
            
        except Exception as e:
            error_msg = str(e)
            print(f"Erro ao processar pergunta {i}: {error_msg}")
            
            # Trata erros específicos do Gemini
            if "finish_reason=2" in error_msg or "bloqueada por segurança" in error_msg:
                sql = "SELECT NULL -- Erro: Resposta bloqueada por segurança do Gemini"
            elif "quota" in error_msg.lower() or "rate limit" in error_msg.lower():
                sql = "SELECT NULL -- Erro: Rate limit ou quota excedida"
            else:
                sql = f"SELECT NULL -- Erro: {error_msg[:100]}"  # Limita tamanho
        
        # Adiciona db_id ao final
        # Extrai db_id do caminho (compatível Windows/Linux)
        db_path = db_path_list[i]
        if os.sep in db_path:
            db_id = os.path.basename(os.path.dirname(db_path))
        else:
            db_id = os.path.basename(db_path).replace('.sqlite', '')
        sql = sql + '\t----- bird -----\t' + db_id
        response_list.append(sql)
        
        # Usa índice original do dataset (start_idx_offset + i) ao invés de apenas i
        original_idx = start_idx_offset + i
        # Salva SQL e prompt juntos em formato de objeto
        # Mantém compatibilidade: se já existe string, converte para objeto
        response_data = {
            'sql': sql,
            'prompt': cur_prompt
        }
        # Usa string como chave para consistência com JSON (chaves numéricas são salvas como string)
        responses_dict[str(original_idx)] = response_data
        
        # Salva iterativamente se output_path foi fornecido (padrão: sempre salva quando output_path existe)
        if output_path:
            try:
                # Cria diretório se não existir
                directory_path = os.path.dirname(output_path)
                if directory_path:
                    os.makedirs(directory_path, exist_ok=True)
                
                # Salva resultados atualizados (JSON sempre converte chaves numéricas para string)
                with open(output_path, 'w', encoding='utf-8') as f:
                    json.dump(responses_dict, f, indent=4, ensure_ascii=False)
            except Exception as save_error:
                print(f"⚠️  Aviso: Erro ao salvar resultado iterativamente: {save_error}")

    return response_list


def decouple_question_schema(datasets, db_root_path):
    """
    Separa questões, caminhos de banco e knowledge do dataset
    """
    question_list = []
    db_path_list = []
    knowledge_list = []
    for i, data in enumerate(datasets):
        question_list.append(data['question'])
        # Usa os.path.join para compatibilidade Windows
        cur_db_path = os.path.join(db_root_path, data['db_id'], f'{data["db_id"]}.sqlite')
        db_path_list.append(cur_db_path)
        knowledge_list.append(data.get('evidence', ''))
    
    return question_list, db_path_list, knowledge_list


def generate_sql_file(sql_lst, output_path=None, start_idx_offset=0):
    """
    Gera arquivo JSON com SQLs gerados
    :param sql_lst: lista de SQLs gerados
    :param output_path: caminho para salvar o arquivo JSON
    :param start_idx_offset: offset para índices no JSON (para manter índices originais do dataset)
    """
    # Se output_path existe, carrega dados existentes para preservar
    if output_path and os.path.exists(output_path):
        try:
            with open(output_path, 'r', encoding='utf-8') as f:
                result = json.load(f)
        except:
            result = {}
    else:
        result = {}
    
    # Adiciona novos SQLs com índices corretos
    for i, sql in enumerate(sql_lst):
        original_idx = start_idx_offset + i
        result[original_idx] = sql
    
    if output_path:
        directory_path = os.path.dirname(output_path)  
        new_directory(directory_path)
        json.dump(result, open(output_path, 'w', encoding='utf-8'), indent=4, ensure_ascii=False)
    
    return result    


if __name__ == '__main__':
    args_parser = argparse.ArgumentParser()
    args_parser.add_argument('--eval_path', type=str, default='')
    args_parser.add_argument('--mode', type=str, default='dev')
    args_parser.add_argument('--use_knowledge', type=str, default='False')
    args_parser.add_argument('--db_root_path', type=str, default='')
    args_parser.add_argument('--api_key', type=str, default=None, help='API Key do Gemini (ou use GEMINI_API_KEY no .env)')
    args_parser.add_argument('--model', type=str, required=True, default='gemini-pro')
    args_parser.add_argument('--data_output_path', type=str)
    args_parser.add_argument('--start_idx', type=int, default=0, help='Índice inicial do dataset original (para manter índices corretos no JSON)')
    args = args_parser.parse_args()
    
    # Se não forneceu --api_key, tenta pegar do ambiente
    if not args.api_key:
        args.api_key = os.environ.get('GEMINI_API_KEY')
        if not args.api_key:
            print("ERRO: API Key não fornecida!")
            print("Forneça via --api_key ou configure GEMINI_API_KEY no arquivo .env")
            sys.exit(1)
    
    eval_data = json.load(open(args.eval_path, 'r', encoding='utf-8'))
    
    question_list, db_path_list, knowledge_list = decouple_question_schema(
        datasets=eval_data, 
        db_root_path=args.db_root_path
    )
    assert len(question_list) == len(db_path_list) == len(knowledge_list)
    
    output_name = os.path.join(args.data_output_path, f'predict_{args.mode}.json')
    
    # Salva iterativamente (após cada pergunta) para evitar perda de dados
    if args.use_knowledge == 'True':
        responses = collect_response_from_gemini(
            db_path_list=db_path_list, 
            question_list=question_list, 
            api_key=args.api_key, 
            model_name=args.model, 
            knowledge_list=knowledge_list,
            output_path=output_name,  # Passa output_path para salvar iterativamente
            start_idx_offset=args.start_idx  # Passa offset para manter índices originais
        )
    else:
        responses = collect_response_from_gemini(
            db_path_list=db_path_list, 
            question_list=question_list, 
            api_key=args.api_key, 
            model_name=args.model, 
            knowledge_list=None,
            output_path=output_name,  # Passa output_path para salvar iterativamente
            start_idx_offset=args.start_idx  # Passa offset para manter índices originais
        )
    
    # NÃO chama generate_sql_file aqui porque:
    # 1. O salvamento iterativo já está funcionando (salva após cada item)
    # 2. generate_sql_file sobrescreveria o arquivo, perdendo resultados anteriores
    # 3. O arquivo já está completo e atualizado pelo salvamento iterativo
    # Se precisar garantir que está completo, apenas verifica se o arquivo existe
    if os.path.exists(output_name):
        print(f"✓ Arquivo de predição salvo em: {output_name}")
        with open(output_name, 'r', encoding='utf-8') as f:
            saved_data = json.load(f)
            print(f"✓ Total de resultados salvos: {len(saved_data)}")

    print('successfully collect results from {} for {} evaluation; Use knowledge: {}'.format(
        args.model, args.mode, args.use_knowledge
    ))

