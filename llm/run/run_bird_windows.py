#!/usr/bin/env python3
"""
Script interativo para Windows - BIRD NLP to SQL Evaluation
Permite escolher dataset, db_id, intervalo de questões (índice inicial e final) e modelo (OpenAI ou Gemini)
"""
import os
import sys
import subprocess
import json

# Carrega variáveis de ambiente do arquivo .env
try:
    from dotenv import load_dotenv
    # Carrega .env do diretório llm/
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    env_path = os.path.join(base_dir, '.env')
    if os.path.exists(env_path):
        load_dotenv(env_path)
        print(f"✓ Arquivo .env carregado de: {env_path}")
    else:
        # Tenta carregar do diretório atual também
        load_dotenv()
except ImportError:
    # Se python-dotenv não estiver instalado, continua sem ele
    print("⚠️  python-dotenv não instalado. Instale com: pip install python-dotenv")
    print("   Continuando sem carregar .env...")


def print_header():
    print("=" * 70)
    print("BIRD - NLP to SQL Evaluation Tool (Windows)")
    print("=" * 70)
    print()


def get_available_datasets():
    """Lista datasets disponíveis"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    data_dir = os.path.join(base_dir, 'data')
    
    datasets = []
    dev_path = os.path.join(data_dir, 'dev.json')
    test_path = os.path.join(data_dir, 'test.json')
    
    if os.path.exists(dev_path):
        datasets.append('dev')
    if os.path.exists(test_path):
        datasets.append('test')
    
    return datasets


def get_available_db_ids(dataset):
    """Lista db_ids disponíveis no dataset com contagem de questões"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    data_file = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    if not os.path.exists(data_file):
        return []
    
    try:
        with open(data_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
        
        # Conta questões por db_id
        db_counts = {}
        for item in data:
            db_id = item.get('db_id', '')
            if db_id:
                db_counts[db_id] = db_counts.get(db_id, 0) + 1
        
        # Retorna lista ordenada de tuplas (db_id, count)
        return sorted(db_counts.items(), key=lambda x: x[0])
    except Exception as e:
        print(f"Erro ao ler dataset: {e}")
        return []


def select_dataset():
    """Permite usuário escolher dataset"""
    datasets = get_available_datasets()
    
    if not datasets:
        print("ERRO: Nenhum dataset encontrado em ./data/")
        return None
    
    print("Datasets disponíveis:")
    for i, ds in enumerate(datasets, 1):
        print(f"  {i}. {ds}")
    
    while True:
        try:
            choice = input(f"\nEscolha o dataset (1-{len(datasets)}) ou 'q' para sair: ").strip()
            if choice.lower() == 'q':
                return None
            idx = int(choice) - 1
            if 0 <= idx < len(datasets):
                return datasets[idx]
            else:
                print(f"Escolha inválida. Digite um número entre 1 e {len(datasets)}")
        except ValueError:
            print("Digite um número válido ou 'q' para sair")


def select_provider():
    """Permite escolher entre OpenAI e Gemini"""
    print("\nEscolha o provedor de LLM:")
    print("  1. OpenAI (GPT-3.5, GPT-4)")
    print("  2. Google Gemini")
    
    while True:
        choice = input("Escolha (1-2): ").strip()
        if choice == '1':
            return 'openai'
        elif choice == '2':
            return 'gemini'
        else:
            print("Escolha inválida. Digite 1 ou 2")


def get_openai_models():
    """Lista modelos OpenAI disponíveis"""
    return [
        ('gpt-3.5-turbo', 'GPT-3.5 Turbo (Recomendado)'),
        ('gpt-4', 'GPT-4'),
        ('gpt-4-turbo-preview', 'GPT-4 Turbo'),
        ('gpt-3.5-turbo-16k', 'GPT-3.5 Turbo 16k'),
    ]


def get_gemini_models():
    """Lista modelos Gemini disponíveis"""
    return [
        ('gemini-2.0-flash-exp', 'Gemini 2.0 Flash Experimental'),
        ('gemini-2.5-flash-lite', 'Gemini 2.5 Flash Lite'),
        ('gemini-2.5-pro', 'Gemini 2.5 Pro'),
        ('gemini-2.5-pro-latest', 'Gemini 2.5 Pro (latest)'),
        ('gemini-3-pro-preview', 'Gemini 3 Pro Preview'),
    ]


def select_model(provider):
    """Permite usuário escolher modelo"""
    if provider == 'openai':
        models = get_openai_models()
    else:
        models = get_gemini_models()
    
    print(f"\nModelos disponíveis ({provider}):")
    for i, (model_id, description) in enumerate(models, 1):
        print(f"  {i}. {description} ({model_id})")
    
    while True:
        try:
            choice = input(f"\nEscolha o modelo (1-{len(models)}) ou 'q' para sair: ").strip()
            if choice.lower() == 'q':
                return None
            idx = int(choice) - 1
            if 0 <= idx < len(models):
                return models[idx][0]
            else:
                print(f"Escolha inválida. Digite um número entre 1 e {len(models)}")
        except ValueError:
            print("Digite um número válido ou 'q' para sair")


def select_db_id(dataset):
    """Permite usuário escolher db_id específico ou todos"""
    db_list = get_available_db_ids(dataset)
    
    if not db_list:
        print("ERRO: Não foi possível ler db_ids do dataset")
        return None, None
    
    print(f"\nBancos de dados disponíveis no dataset '{dataset}':")
    print(f"  0. TODOS os bancos")
    for i, (db_id, count) in enumerate(db_list, 1):
        print(f"  {i}. {db_id} ({count} questões)")
    
    while True:
        try:
            choice = input(f"\nEscolha o banco de dados (0-{len(db_list)}) ou 'q' para sair: ").strip()
            if choice.lower() == 'q':
                return 'CANCELED', None
            idx = int(choice)
            if idx == 0:
                return None, None  # None = todos os bancos
            elif 1 <= idx <= len(db_list):
                selected_db_id = db_list[idx - 1][0]
                count = db_list[idx - 1][1]
                return selected_db_id, count
            else:
                print(f"Escolha inválida. Digite um número entre 0 e {len(db_list)}")
        except ValueError:
            print("Digite um número válido ou 'q' para sair")


def select_question_range(max_questions):
    """Permite escolher o intervalo de questões a processar (índice inicial e final)"""
    print(f"\nEscolha o intervalo de questões a processar:")
    print(f"  Total disponível: {max_questions} questões (índices 0 a {max_questions - 1})")
    print(f"  Exemplo: começar em 0 e terminar em 99 processará questões 0-99 (100 questões)")
    
    while True:
        try:
            start_input = input(f"Índice inicial (0-{max_questions - 1}) ou Enter para começar do início: ").strip()
            if not start_input:
                start_idx = 0
            else:
                start_idx = int(start_input)
                if start_idx < 0 or start_idx >= max_questions:
                    print(f"Índice inicial deve estar entre 0 e {max_questions - 1}")
                    continue
            
            end_input = input(f"Índice final ({start_idx}-{max_questions - 1}) ou Enter para processar até o fim: ").strip()
            if not end_input:
                end_idx = max_questions - 1
            else:
                end_idx = int(end_input)
                if end_idx < start_idx or end_idx >= max_questions:
                    print(f"Índice final deve estar entre {start_idx} e {max_questions - 1}")
                    continue
            
            num_questions = end_idx - start_idx + 1
            print(f"\n✓ Processará questões do índice {start_idx} ao {end_idx} ({num_questions} questões)")
            return start_idx, end_idx
            
        except ValueError:
            print("Digite números válidos")
        except KeyboardInterrupt:
            return None, None


def select_knowledge():
    """Pergunta se quer usar knowledge"""
    print("\nUsar Knowledge (evidence)?")
    print("  1. Sim (com knowledge)")
    print("  2. Não (sem knowledge)")
    
    while True:
        choice = input("Escolha (1-2): ").strip()
        if choice == '1':
            return True
        elif choice == '2':
            return False
        else:
            print("Escolha inválida. Digite 1 ou 2")


def generate_prompt_for_question(dataset, question_idx, db_id=None, use_knowledge=False, provider='gemini'):
    """
    Gera o prompt completo que será enviado para o LLM para uma questão específica.
    
    Args:
        dataset (str): Nome do dataset ('dev', 'test', etc.)
        question_idx (int): Índice da questão no dataset
        db_id (str, optional): ID do banco de dados. Se None, será obtido do dataset
        use_knowledge (bool): Se True, inclui knowledge/evidence no prompt
        provider (str): Provedor do LLM ('gemini' ou 'openai')
    
    Returns:
        str: Prompt completo formatado com o índice da questão
    """
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    
    # Importa a função utilitária
    sys.path.insert(0, os.path.join(base_dir, 'src'))
    from prompt_generator import generate_prompt_from_dataset_item
    
    # Carrega o dataset
    data_file = os.path.join(base_dir, 'data', f'{dataset}.json')
    if not os.path.exists(data_file):
        raise FileNotFoundError(f"Dataset não encontrado: {data_file}")
    
    with open(data_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    if question_idx < 0 or question_idx >= len(data):
        raise IndexError(f"Índice {question_idx} fora do range do dataset (0-{len(data)-1})")
    
    # Obtém o item do dataset
    data_item = data[question_idx]
    
    # Se db_id foi especificado, filtra por ele
    if db_id and data_item.get('db_id') != db_id:
        # Procura no dataset por um item com esse db_id e índice próximo
        for i, item in enumerate(data):
            if item.get('db_id') == db_id:
                # Ajusta o índice se necessário
                if i == question_idx or (not db_id):
                    data_item = item
                    break
    
    # Remove knowledge se não deve ser usado
    if not use_knowledge:
        data_item = data_item.copy()
        data_item.pop('evidence', None)
    
    # Caminho raiz dos bancos de dados
    db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
    
    # Gera o prompt
    prompt = generate_prompt_from_dataset_item(
        data_item=data_item,
        db_root_path=db_root_path,
        question_idx=question_idx,
        provider=provider
    )
    
    return prompt


def get_api_key(provider):
    """Pede API key do usuário"""
    env_var = 'OPENAI_API_KEY' if provider == 'openai' else 'GEMINI_API_KEY'
    api_key = os.environ.get(env_var)
    
    if api_key:
        use_env = input(f"\nAPI Key encontrada em variável de ambiente ({env_var}). Usar? (s/n): ").strip().lower()
        if use_env == 's':
            return api_key
    
    print(f"\nDigite sua {provider.upper()} API Key:")
    api_key = input("API Key: ").strip()
    
    if not api_key:
        print(f"ERRO: API Key é obrigatória!")
        return None
    
    return api_key


def filter_dataset(dataset, db_id=None, start_idx=None, end_idx=None):
    """Filtra dataset por db_id e/ou intervalo de índices"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    data_file = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    if not os.path.exists(data_file):
        print(f"ERRO: Arquivo {data_file} não encontrado")
        return []
    
    with open(data_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Filtra por db_id se especificado
    if db_id and db_id != 'CANCELED':
        data = [item for item in data if item.get('db_id') == db_id]
        print(f"  ✓ Filtrado por db_id: {db_id} ({len(data)} questões encontradas)")
    
    # Aplica intervalo de índices se especificado
    if start_idx is not None and end_idx is not None:
        if start_idx < 0:
            start_idx = 0
        if end_idx >= len(data):
            end_idx = len(data) - 1
        data = data[start_idx:end_idx + 1]
        print(f"  ✓ Selecionado intervalo: índices {start_idx} a {end_idx} ({len(data)} questões)")
    elif start_idx is not None:
        # Apenas início especificado
        if start_idx < 0:
            start_idx = 0
        data = data[start_idx:]
        print(f"  ✓ Selecionado a partir do índice {start_idx} ({len(data)} questões)")
    elif end_idx is not None:
        # Apenas fim especificado
        if end_idx >= len(data):
            end_idx = len(data) - 1
        data = data[:end_idx + 1]
        print(f"  ✓ Selecionado até o índice {end_idx} ({len(data)} questões)")
    
    return data


def run_request(dataset, provider, model, api_key, use_knowledge, output_suffix, db_id=None, start_idx=None, end_idx=None):  
    """Executa gpt_request.py ou gemini_request.py com os parâmetros especificados"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    
    # Filtra dataset se necessário
    needs_filtering = (db_id is not None and db_id != 'CANCELED') or (start_idx is not None) or (end_idx is not None)
    
    if needs_filtering:
        filtered_data = filter_dataset(dataset, db_id, start_idx, end_idx)
        temp_file = os.path.join(base_dir, 'data', f'{dataset}_temp.json')
        with open(temp_file, 'w', encoding='utf-8') as f:
            json.dump(filtered_data, f, indent=2, ensure_ascii=False)
        eval_path = temp_file
        print(f"  ✓ Arquivo temporário criado: {os.path.basename(temp_file)} ({len(filtered_data)} questões)")
    else:
        eval_path = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
    mode = dataset
    model_safe = model.replace("-", "_").replace(".", "_")
    data_output_path = os.path.join(base_dir, 'exp_result', f'{provider}_{model_safe}_{output_suffix}')
    
    # Cria diretório de saída
    os.makedirs(data_output_path, exist_ok=True)
    
    # Converte para caminhos relativos (para compatibilidade)
    eval_path_rel = os.path.relpath(eval_path, base_dir).replace('\\', '/')
    db_root_path_rel = os.path.relpath(db_root_path, base_dir).replace('\\', '/') + '/'
    data_output_path_rel = os.path.relpath(data_output_path, base_dir).replace('\\', '/') + '/'
    
    # Escolhe script baseado no provider
    if provider == 'openai':
        script_name = './src/gpt_request.py'
        engine_param = '--engine'
    else:
        script_name = './src/gemini_request.py'
        engine_param = '--model'
    
    # Usa o mesmo Python que está executando este script
    import sys
    python_exe = sys.executable
    
    cmd = [
        python_exe, '-u', script_name,
        '--db_root_path', db_root_path_rel,
        '--api_key', api_key,
        '--mode', mode,
        engine_param, model,
        '--eval_path', eval_path_rel,
        '--data_output_path', data_output_path_rel,
        '--use_knowledge', 'True' if use_knowledge else 'False',
    ]
    
    # Adiciona start_idx se foi especificado (para manter índices corretos no JSON)
    if start_idx is not None:
        cmd.extend(['--start_idx', str(start_idx)])
    
    if provider == 'openai':
        cmd.extend(['--chain_of_thought', 'False'])
    
    print(f"\n{'='*70}")
    print(f"Executando: {provider.upper()} - {model}")
    if db_id:
        print(f"  Banco: {db_id}")
    if start_idx is not None or end_idx is not None:
        if start_idx is not None and end_idx is not None:
            print(f"  Intervalo: índices {start_idx} a {end_idx} ({end_idx - start_idx + 1} questões)")
        elif start_idx is not None:
            print(f"  A partir do índice: {start_idx}")
        elif end_idx is not None:
            print(f"  Até o índice: {end_idx}")
    print(f"  Knowledge: {'Sim' if use_knowledge else 'Não'}")
    print(f"Diretório de trabalho: {base_dir}")
    print(f"{'='*70}\n")
    
    result = subprocess.run(cmd, cwd=base_dir)
    
    # Remove arquivo temporário se foi criado
    if needs_filtering:
        try:
            if os.path.exists(eval_path) and 'temp' in eval_path:
                os.remove(eval_path)
                print(f"  ✓ Arquivo temporário removido")
        except Exception as e:
            print(f"  ⚠ Aviso: Não foi possível remover arquivo temporário: {e}")
    
    return result.returncode == 0


def main():
    # Muda para o diretório correto (llm/)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    os.chdir(base_dir)
    
    print_header()
    
    # Seleciona provider
    provider = select_provider()
    if not provider:
        print("Operação cancelada.")
        return
    
    # Seleciona modelo
    model = select_model(provider)
    if not model:
        print("Operação cancelada.")
        return
    
    # Seleciona dataset
    dataset = select_dataset()
    if not dataset:
        print("Operação cancelada.")
        return
    
    # Seleciona db_id
    db_id, max_questions = select_db_id(dataset)
    if db_id == 'CANCELED':
        print("Operação cancelada.")
        return
    
    # Seleciona intervalo de questões (índice inicial e final)
    start_idx = None
    end_idx = None
    
    if max_questions:
        result = select_question_range(max_questions)
        if result[0] is not None and result[1] is not None:
            start_idx, end_idx = result
    else:
        # Se selecionou TODOS, ainda pode escolher intervalo
        script_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.dirname(script_dir)
        data_file = os.path.join(base_dir, 'data', f'{dataset}.json')
        with open(data_file, 'r', encoding='utf-8') as f:
            all_data = json.load(f)
        total = len(all_data) if not db_id else max_questions
        result = select_question_range(total)
        if result[0] is not None and result[1] is not None:
            start_idx, end_idx = result
    
    # Seleciona knowledge
    use_knowledge = select_knowledge()
    
    # Pede API key
    api_key = get_api_key(provider)
    if not api_key:
        print("Operação cancelada.")
        return
    
    print(f"\n{'='*70}")
    print("CONFIGURAÇÃO:")
    print(f"  Provider: {provider.upper()}")
    print(f"  Modelo: {model}")
    print(f"  Dataset: {dataset}")
    print(f"  Banco de dados: {db_id if db_id else 'TODOS'}")
    if start_idx is not None or end_idx is not None:
        if start_idx is not None and end_idx is not None:
            print(f"  Intervalo: índices {start_idx} a {end_idx} ({end_idx - start_idx + 1} questões)")
        elif start_idx is not None:
            print(f"  A partir do índice: {start_idx}")
        elif end_idx is not None:
            print(f"  Até o índice: {end_idx}")
    else:
        print(f"  Intervalo: TODAS as questões")
    print(f"  Knowledge: {'Sim' if use_knowledge else 'Não'}")
    print(f"{'='*70}\n")
    
    confirm = input("Confirmar e executar? (s/n): ").strip().lower()
    if confirm != 's':
        print("Operação cancelada.")
        return
    
    # Executa
    output_suffix = f'{dataset}_kg' if use_knowledge else dataset
    success = run_request(dataset, provider, model, api_key, use_knowledge, output_suffix, db_id, start_idx, end_idx)
    
    if success:
        print("\n✓ Experimento concluído com sucesso!")
        print("\nPróximos passos:")
        print("  1. Execute: python run_evaluate_windows.py")
        print("  2. Execute: python generate_csv.py para gerar CSV com resultados")
    else:
        print("\n✗ Experimento falhou. Verifique os erros acima.")


if __name__ == '__main__':
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nOperação cancelada pelo usuário.")
        sys.exit(0)
