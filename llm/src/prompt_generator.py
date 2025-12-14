#!/usr/bin/env python3
"""
Utilitário para gerar prompts completos que são enviados para os LLMs
Inclui o índice da questão no prompt gerado
"""
import os
import sys
import sqlite3
import json
import csv
from typing import List, Dict, Optional

# Adiciona o diretório src ao path para importar funções dos outros módulos
script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

# Importa funções de geração de prompt dos módulos existentes
try:
    # Tenta importar do mesmo diretório
    from gemini_request import generate_schema_prompt, generate_comment_prompt, nice_look_table
except ImportError:
    # Se não conseguir importar, tenta importar do diretório pai
    try:
        import sys
        import os
        parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if parent_dir not in sys.path:
            sys.path.insert(0, parent_dir)
        from src.gemini_request import generate_schema_prompt, generate_comment_prompt, nice_look_table
    except ImportError:
        # Se não conseguir importar, define funções locais
        def nice_look_table(column_names, values):
            """Formata valores em tabela"""
            rows = []
            if not values:
                return ""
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
            """Extract CREATE DDLs and optionally sample rows from database"""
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
                    # Formata valores em tabela usando a função nice_look_table
                    rows_prompt = nice_look_table(column_names=column_names, values=values)
                    verbose_prompt = "/* \n {} example rows: \n SELECT * FROM {} LIMIT {}; \n {} \n */".format(num_rows, cur_table, num_rows, rows_prompt)
                    schemas[table[0]] = "{} \n {}".format(create_prompt, verbose_prompt)
            
            for _, v in schemas.items():
                full_schema_prompt_list.append(v)
            
            schema_prompt = "\n\n".join(full_schema_prompt_list)
            conn.close()
            return schema_prompt

        def generate_comment_prompt(question, knowledge=None):
            """Gera prompt de comentários no formato Gemini"""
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


def generate_prompt_with_index(db_path, question, question_idx, knowledge=None, provider='gemini'):
    """
    Gera o prompt completo que será enviado para o LLM, incluindo o índice da questão.
    
    Args:
        db_path (str): Caminho para o arquivo do banco de dados SQLite
        question (str): A pergunta em linguagem natural
        question_idx (int): Índice da questão no dataset
        knowledge (str, optional): Conhecimento externo (evidence) se disponível
        provider (str): Provedor do LLM ('gemini' ou 'openai'). Default: 'gemini'
    
    Returns:
        str: Prompt completo formatado com o índice da questão
    """
    # Gera o schema do banco de dados
    schema_prompt = generate_schema_prompt(db_path, num_rows=None)
    
    if provider == 'gemini':
        # Formato Gemini
        header, comment_prompt = generate_comment_prompt(question, knowledge)
        
        # Adiciona informação do índice da questão no header
        header_with_idx = header.replace(
            "You are a SQL query generator for academic research.",
            f"You are a SQL query generator for academic research.\n\nQuestion Index: {question_idx}"
        )
        
        combined_prompt = header_with_idx + '\n\n' + schema_prompt + comment_prompt
        
    else:
        # Formato OpenAI/GPT
        try:
            from gpt_request import generate_comment_prompt as gpt_generate_comment_prompt
        except ImportError:
            # Fallback se não conseguir importar
            def gpt_generate_comment_prompt(question, knowledge=None):
                pattern_prompt_no_kg = "-- Using valid SQLite, answer the following questions for the tables provided above."
                pattern_prompt_kg = "-- Using valid SQLite and understading External Knowledge, answer the following questions for the tables provided above."
                question_prompt = "-- {}".format(question)
                knowledge_prompt = "-- External Knowledge: {}".format(knowledge) if knowledge else None
                
                if not knowledge_prompt:
                    result_prompt = pattern_prompt_no_kg + '\n' + question_prompt
                else:
                    result_prompt = knowledge_prompt + '\n' + pattern_prompt_kg + '\n' + question_prompt
                
                return result_prompt
        
        comment_prompt = gpt_generate_comment_prompt(question, knowledge)
        
        # Adiciona informação do índice no início do prompt
        idx_header = f"-- Question Index: {question_idx}\n"
        combined_prompt = idx_header + schema_prompt + '\n\n' + comment_prompt
    
    return combined_prompt


def generate_prompt_from_dataset_item(data_item, db_root_path, question_idx, provider='gemini'):
    """
    Gera o prompt completo a partir de um item do dataset JSON.
    
    Args:
        data_item (dict): Item do dataset contendo 'question', 'db_id', e opcionalmente 'evidence'
        db_root_path (str): Caminho raiz para os bancos de dados
        question_idx (int): Índice da questão no dataset
        provider (str): Provedor do LLM ('gemini' ou 'openai'). Default: 'gemini'
    
    Returns:
        str: Prompt completo formatado
    """
    question = data_item.get('question', '')
    db_id = data_item.get('db_id', '')
    knowledge = data_item.get('evidence', None)
    
    # Constrói o caminho do banco de dados
    db_path = os.path.join(db_root_path, db_id, f'{db_id}.sqlite')
    
    if not os.path.exists(db_path):
        raise FileNotFoundError(f"Banco de dados não encontrado: {db_path}")
    
    return generate_prompt_with_index(db_path, question, question_idx, knowledge, provider)


def determine_bench_name(dataset_name: str) -> str:
    """
    Determina o nome do benchmark baseado no nome do dataset.
    
    Args:
        dataset_name (str): Nome do dataset (ex: 'dev', 'dev_pt', 'test')
    
    Returns:
        str: 'bird_pt' se for dataset em português, 'bird_en' caso contrário
    """
    if 'pt' in dataset_name.lower() or 'portuguese' in dataset_name.lower():
        return 'bird_pt'
    return 'bird_en'


def export_prompts_to_file(
    dataset: str,
    output_file: str,
    db_root_path: str,
    provider: str = 'gemini',
    use_knowledge: bool = True,
    start_idx: Optional[int] = None,
    end_idx: Optional[int] = None,
    output_format: str = 'csv'
):
    """
    Exporta todos os prompts gerados para um arquivo CSV ou JSON.
    
    Args:
        dataset (str): Nome do dataset ('dev', 'dev_pt', 'test', etc.)
        output_file (str): Caminho do arquivo de saída
        db_root_path (str): Caminho raiz para os bancos de dados
        provider (str): Provedor do LLM ('gemini' ou 'openai'). Default: 'gemini'
        use_knowledge (bool): Se True, inclui knowledge/evidence nos prompts. Default: True
        start_idx (int, optional): Índice inicial para processar. Se None, começa do início
        end_idx (int, optional): Índice final para processar. Se None, processa até o fim
        output_format (str): Formato de saída ('csv' ou 'json'). Default: 'csv'
    
    Returns:
        int: Número de prompts exportados
    """
    # Determina o nome do benchmark
    bench_name = determine_bench_name(dataset)
    
    # Carrega o dataset
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)
    data_file = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    if not os.path.exists(data_file):
        raise FileNotFoundError(f"Dataset não encontrado: {data_file}")
    
    with open(data_file, 'r', encoding='utf-8') as f:
        data = json.load(f)
    
    # Determina intervalo de processamento
    if start_idx is None:
        start_idx = 0
    if end_idx is None:
        end_idx = len(data) - 1
    
    # Valida índices
    if start_idx < 0:
        start_idx = 0
    if end_idx >= len(data):
        end_idx = len(data) - 1
    if start_idx > end_idx:
        raise ValueError(f"start_idx ({start_idx}) deve ser menor ou igual a end_idx ({end_idx})")
    
    # Lista para armazenar os prompts
    prompts_data = []
    
    print(f"Gerando prompts para questões {start_idx} a {end_idx} (total: {end_idx - start_idx + 1})...")
    
    # Gera prompts para cada questão no intervalo
    for idx in range(start_idx, end_idx + 1):
        try:
            data_item = data[idx]
            
            # Remove knowledge se não deve ser usado
            if not use_knowledge:
                data_item = data_item.copy()
                data_item.pop('evidence', None)
            
            # Gera o prompt
            prompt = generate_prompt_from_dataset_item(
                data_item=data_item,
                db_root_path=db_root_path,
                question_idx=idx,
                provider=provider
            )
            
            # Adiciona aos dados
            prompts_data.append({
                'bench': bench_name,
                'index': idx,
                'prompt': prompt
            })
            
            # Mostra progresso a cada 10 questões
            if (idx - start_idx + 1) % 10 == 0:
                print(f"  Processadas {idx - start_idx + 1}/{end_idx - start_idx + 1} questões...")
        
        except Exception as e:
            print(f"  ⚠️  Erro ao processar questão {idx}: {e}")
            # Adiciona entrada com erro
            prompts_data.append({
                'bench': bench_name,
                'index': idx,
                'prompt': f'[ERRO: {str(e)}]'
            })
    
    # Exporta para arquivo
    if output_format.lower() == 'json':
        # Exporta como JSON
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(prompts_data, f, indent=2, ensure_ascii=False)
        print(f"✓ {len(prompts_data)} prompts exportados para JSON: {output_file}")
    
    else:
        # Exporta como CSV
        with open(output_file, 'w', encoding='utf-8', newline='') as f:
            writer = csv.DictWriter(f, fieldnames=['bench', 'index', 'prompt'])
            writer.writeheader()
            writer.writerows(prompts_data)
        print(f"✓ {len(prompts_data)} prompts exportados para CSV: {output_file}")
    
    return len(prompts_data)


if __name__ == '__main__':
    """
    Exemplo de uso da função
    """
    import argparse
    
    parser = argparse.ArgumentParser(
        description='Gera e exporta prompts completos com índice da questão',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Exemplos de uso:

  # Exportar prompts do dataset dev_pt:
  python prompt_generator.py --mode export --dataset dev_pt --output prompts.csv

  # Gerar um prompt único:
  python prompt_generator.py --mode single --db_path data/dev_databases/california_schools/california_schools.sqlite --question "Qual é o endereço?" --question_idx 0
        """
    )
    parser.add_argument('--mode', type=str, choices=['single', 'export'], default=None,
                       help='Modo: single (gera um prompt) ou export (exporta todos). Se não especificado, detecta automaticamente.')
    
    # Argumentos para modo single
    parser.add_argument('--db_path', type=str, default=None, help='Caminho para o banco de dados SQLite')
    parser.add_argument('--question', type=str, default=None, help='Pergunta em linguagem natural')
    parser.add_argument('--question_idx', type=int, default=None, help='Índice da questão')
    parser.add_argument('--knowledge', type=str, default=None, help='Conhecimento externo (opcional)')
    
    # Argumentos para modo export
    parser.add_argument('--dataset', type=str, default=None, help='Nome do dataset (ex: dev, dev_pt)')
    parser.add_argument('--start_idx', type=int, default=None, help='Índice inicial (para export)')
    parser.add_argument('--end_idx', type=int, default=None, help='Índice final (para export)')
    parser.add_argument('--use_knowledge', action='store_true', help='Incluir knowledge/evidence nos prompts')
    
    # Argumentos comuns
    parser.add_argument('--provider', type=str, default='gemini', choices=['gemini', 'openai'], help='Provedor do LLM')
    parser.add_argument('--output', type=str, default=None, help='Arquivo de saída')
    parser.add_argument('--format', type=str, default='csv', choices=['csv', 'json'], help='Formato de saída (csv ou json)')
    
    args = parser.parse_args()
    
    # Detecta o modo automaticamente se não foi especificado
    if args.mode is None:
        if args.dataset:
            args.mode = 'export'
        elif args.db_path and args.question and args.question_idx is not None:
            args.mode = 'single'
        else:
            # Se não tem argumentos suficientes, mostra ajuda
            parser.print_help()
            print("\nERRO: Especifique --mode ou forneça argumentos suficientes para detectar o modo automaticamente.")
            print("  Use --mode export com --dataset para exportar prompts")
            print("  Use --mode single com --db_path, --question e --question_idx para gerar um prompt único")
            sys.exit(1)
    
    if args.mode == 'export':
        # Modo export: exporta todos os prompts
        if not args.dataset:
            print("ERRO: --dataset é obrigatório no modo export")
            sys.exit(1)
        
        if not args.output:
            args.output = f'prompts_{args.dataset}.{args.format}'
        
        # Detecta caminho do banco de dados
        script_dir = os.path.dirname(os.path.abspath(__file__))
        base_dir = os.path.dirname(script_dir)
        db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
        
        export_prompts_to_file(
            dataset=args.dataset,
            output_file=args.output,
            db_root_path=db_root_path,
            provider=args.provider,
            use_knowledge=args.use_knowledge,
            start_idx=args.start_idx,
            end_idx=args.end_idx,
            output_format=args.format
        )
    
    else:
        # Modo single: gera um prompt único
        if not args.db_path or not args.question or args.question_idx is None:
            print("ERRO: --db_path, --question e --question_idx são obrigatórios no modo single")
            sys.exit(1)
        
        prompt = generate_prompt_with_index(
            db_path=args.db_path,
            question=args.question,
            question_idx=args.question_idx,
            knowledge=args.knowledge,
            provider=args.provider
        )
        
        if args.output:
            with open(args.output, 'w', encoding='utf-8') as f:
                f.write(prompt)
            print(f"Prompt salvo em: {args.output}")
        else:
            print("=" * 80)
            print("PROMPT GERADO:")
            print("=" * 80)
            print(prompt)
            print("=" * 80)

