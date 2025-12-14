#!/usr/bin/env python3
"""
Script para gerar CSV com resultados de avaliação BIRD
Combina dados de predição, dados originais e resultados de execução SQL
"""
import os
import json
import argparse
import csv
import sqlite3
import multiprocessing as mp
from func_timeout import func_timeout, FunctionTimedOut

def load_json(file_path):
    """Carrega arquivo JSON com tratamento de erros e suporte a formato misto"""
    try:
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        
        # Tenta carregar normalmente primeiro
        try:
            return json.loads(content)
        except json.JSONDecodeError as e:
            print(f"⚠️  Erro ao carregar JSON: {e}")
            print(f"   Tentando corrigir arquivo...")
            
            # Tenta corrigir JSON comum: vírgulas faltando antes de fechar chaves
            import re
            # Remove vírgulas antes de } ou ]
            content = re.sub(r',\s*}', '}', content)
            content = re.sub(r',\s*]', ']', content)
            # Adiciona vírgula antes de } se não houver (exceto no último item)
            # Mas isso é mais complexo, então vamos tentar uma abordagem diferente
            
            # Tenta carregar novamente
            try:
                return json.loads(content)
            except json.JSONDecodeError as e2:
                # Se ainda falhar, tenta reparar manualmente
                print(f"   Tentando reparação manual...")
                # Verifica se o arquivo termina corretamente
                content = content.strip()
                
                # Conta quantas chaves abrem e fecham
                open_braces = content.count('{')
                close_braces = content.count('}')
                
                # Se faltam chaves de fechamento, adiciona
                if open_braces > close_braces:
                    missing = open_braces - close_braces
                    # Remove vírgula no final se houver antes de adicionar }
                    if content.rstrip().endswith(','):
                        content = content.rstrip()[:-1]
                    content = content + '\n' + '}' * missing
                elif not content.endswith('}'):
                    # Se não termina com }, adiciona
                    if content.rstrip().endswith(','):
                        content = content.rstrip()[:-1] + '\n}'
                    else:
                        content = content + '\n}'
                elif content.endswith(',}'):
                    # Remove vírgula antes do último }
                    content = content[:-2] + '\n}'
                
                try:
                    return json.loads(content)
                except Exception as e3:
                    print(f"❌ Não foi possível corrigir o JSON automaticamente.")
                    print(f"   Erro: {e3}")
                    print(f"   Linha aproximada do erro: {getattr(e, 'lineno', 'desconhecida')}")
                    raise e3
    except Exception as e:
        print(f"❌ Erro ao abrir arquivo: {e}")
        raise

def _execute_sql_internal(sql, db_path):
    """Função interna para executar SQL (usada com func_timeout)"""
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    cursor.execute(sql)
    rows = cursor.fetchall()
    conn.close()
    return rows

def execute_sql(sql, db_path, timeout=30.0):
    """Executa SQL e retorna resultado ou erro"""
    try:
        rows = func_timeout(timeout, _execute_sql_internal, args=(sql, db_path))
        return {'success': True, 'result': rows, 'error': None}
    except FunctionTimedOut:
        return {'success': False, 'result': None, 'error': 'timeout'}
    except Exception as e:
        return {'success': False, 'result': None, 'error': str(e)}

def compare_results(pred_result, gt_result):
    """Compara resultados de SQL"""
    if not pred_result['success'] or not gt_result['success']:
        return False
    
    try:
        pred_set = set(pred_result['result'])
        gt_set = set(gt_result['result'])
        return pred_set == gt_set
    except:
        return False

def process_single_item(args):
    """Processa um único item (para paralelização)"""
    idx, predicted_sql, original_item, db_root_path, timeout = args
    
    # Extrai SQL e db_name do predicted_sql
    # Suporta formato antigo (string) e novo (objeto com 'sql' e 'prompt')
    if isinstance(predicted_sql, dict):
        # Formato novo: objeto com 'sql' e 'prompt'
        sql_str = predicted_sql.get('sql', '')
        if '\t----- bird -----\t' in sql_str:
            sql, db_name = sql_str.split('\t----- bird -----\t')
        else:
            sql = sql_str
            db_name = original_item.get('db_id', '')
    elif isinstance(predicted_sql, str):
        # Formato antigo: string direta
        if '\t----- bird -----\t' in predicted_sql:
            sql, db_name = predicted_sql.split('\t----- bird -----\t')
        else:
            sql = predicted_sql
            db_name = original_item.get('db_id', '')
    else:
        sql = ""
        db_name = original_item.get('db_id', '')
    
    db_path = os.path.join(db_root_path, db_name, f'{db_name}.sqlite')
    
    # Executa SQL predito
    pred_result = execute_sql(sql, db_path, timeout)
    
    # Executa SQL original (ground truth)
    gt_sql = original_item.get('SQL', '')
    gt_result = execute_sql(gt_sql, db_path, timeout)
    
    # Compara resultados (EX - Execution Accuracy)
    is_correct = compare_results(pred_result, gt_result)
    
    # Extrai prompt se disponível (formato novo)
    prompt = ''
    if isinstance(predicted_sql, dict):
        prompt = predicted_sql.get('prompt', '')
    
    return {
        'question_id': original_item.get('question_id', idx),
        'db_id': db_name,
        'difficulty': original_item.get('difficulty', 'unknown'),
        'question': original_item.get('question', ''),
        'ground_truth_sql': gt_sql,
        'predicted_sql': sql,
        'prompt': prompt,  # Prompt usado para gerar a predição
        'predicted_success': pred_result['success'],
        'predicted_error': pred_result['error'],
        'ground_truth_success': gt_result['success'],
        'ground_truth_error': gt_result['error'],
        'is_correct': is_correct  # EX (Execution Accuracy)
    }

def main():
    parser = argparse.ArgumentParser(description='Gera CSV com resultados de avaliação BIRD')
    parser.add_argument('--predicted_path', type=str, required=True, help='Caminho para arquivo predict_*.json')
    parser.add_argument('--original_data', type=str, required=True, help='Caminho para dev.json')
    parser.add_argument('--gold_sql', type=str, default='', help='Caminho para dev_gold.sql (opcional)')
    parser.add_argument('--db_root_path', type=str, required=True, help='Caminho para dev_databases')
    parser.add_argument('--output', type=str, required=True, help='Caminho para arquivo CSV de saída')
    parser.add_argument('--timeout', type=float, default=30.0, help='Timeout para execução SQL')
    parser.add_argument('--num_cpus', type=int, default=4, help='Número de CPUs para paralelização')
    
    args = parser.parse_args()
    
    # Carrega dados
    print(f"Carregando arquivo de predição: {args.predicted_path}")
    predicted_data = load_json(args.predicted_path)
    
    print(f"Carregando dados originais: {args.original_data}")
    original_data = load_json(args.original_data)
    
    # Cria mapeamento question_id -> item (para suportar datasets onde question_id != índice do array)
    question_id_map = {}
    index_to_item_map = {}  # Mapeia índice do array -> item
    for idx, item in enumerate(original_data):
        qid = item.get('question_id')
        if qid is not None:
            question_id_map[qid] = item
        index_to_item_map[idx] = item
    
    # Prepara dados para processamento
    # IMPORTANTE: Os índices em predict_*.json correspondem ao question_id original do dataset,
    # não necessariamente ao índice do array. Isso acontece porque:
    # - Quando start_idx é usado, o índice salvo é: start_idx_offset + i (onde i é o índice no loop)
    # - O start_idx_offset geralmente corresponde ao question_id original
    # 
    # Estratégia: SEMPRE usa question_id primeiro, depois valida com db_id
    items_to_process = []
    for idx_str, predicted_sql in predicted_data.items():
        idx = int(idx_str)
        original_item = None
        
        # Extrai db_id do SQL predito para validação
        if isinstance(predicted_sql, dict):
            sql_str = predicted_sql.get('sql', '')
        else:
            sql_str = predicted_sql if isinstance(predicted_sql, str) else ''
        
        predicted_db_id = None
        if '\t----- bird -----\t' in sql_str:
            _, predicted_db_id = sql_str.split('\t----- bird -----\t', 1)
        
        # Estratégia 1: Busca pelo question_id (mais confiável)
        # O índice no predict_*.json geralmente corresponde ao question_id original
        if idx in question_id_map:
            candidate_item = question_id_map[idx]
            original_db_id = candidate_item.get('db_id', '')
            
            # Valida db_id se disponível
            if predicted_db_id and original_db_id:
                if predicted_db_id == original_db_id:
                    original_item = candidate_item
                else:
                    print(f"⚠️  Aviso: question_id {idx} encontrado mas db_id não corresponde!")
                    print(f"   db_id do SQL predito: {predicted_db_id}")
                    print(f"   db_id do item original: {original_db_id}")
                    print(f"   Tentando buscar pelo índice do array...")
            else:
                # Se não tem db_id para validar, usa o item encontrado
                original_item = candidate_item
        
        # Estratégia 2: Se não encontrou pelo question_id, tenta pelo índice do array
        # (útil quando question_id não corresponde ao índice no predict)
        if original_item is None:
            if idx < len(original_data):
                candidate_item = original_data[idx]
                original_db_id = candidate_item.get('db_id', '')
                
                # Valida db_id se disponível
                if predicted_db_id and original_db_id:
                    if predicted_db_id == original_db_id:
                        original_item = candidate_item
                        print(f"✓ Índice {idx} mapeado via posição do array (question_id: {candidate_item.get('question_id')})")
                    else:
                        print(f"⚠️  Aviso: Índice {idx} do array tem db_id diferente!")
                        print(f"   db_id do SQL predito: {predicted_db_id}")
                        print(f"   db_id do item no array: {original_db_id}")
                else:
                    # Se não tem db_id para validar, usa o item encontrado
                    original_item = candidate_item
        
        # Estratégia 3: Se ainda não encontrou, busca pelo db_id (último recurso)
        if original_item is None and predicted_db_id:
            # Busca item com mesmo db_id e question_id mais próximo ao índice
            best_match = None
            min_diff = float('inf')
            
            for item in original_data:
                if item.get('db_id') == predicted_db_id:
                    item_qid = item.get('question_id')
                    if item_qid is not None:
                        diff = abs(item_qid - idx)
                        if diff < min_diff:
                            min_diff = diff
                            best_match = item
            
            if best_match and min_diff <= 50:  # Margem razoável
                original_item = best_match
                print(f"✓ Índice {idx} mapeado para question_id {best_match.get('question_id')} via db_id {predicted_db_id} (diferença: {min_diff})")
        
        if original_item:
            items_to_process.append((idx, predicted_sql, original_item, args.db_root_path, args.timeout))
        else:
            print(f"❌ Erro: Não foi possível encontrar item correspondente para índice {idx}. Pulando...")
    
    print(f"Processando {len(items_to_process)} questões...")
    
    # Processa em paralelo
    with mp.Pool(processes=args.num_cpus) as pool:
        results = pool.map(process_single_item, items_to_process)
    
    # Gera CSV
    print(f"Gerando CSV: {args.output}")
    fieldnames = [
        'question_id', 'db_id', 'question', 'predicted_sql', 'ground_truth_sql', 'prompt',
        'predicted_success', 'predicted_error', 'ground_truth_success', 
        'ground_truth_error', 'is_correct', 'difficulty'
    ]
    
    with open(args.output, 'w', newline='', encoding='utf-8') as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        
        for result in results:
            writer.writerow(result)
    
    # Estatísticas
    total = len(results)
    correct = sum(1 for r in results if r['is_correct'])
    accuracy = (correct / total * 100) if total > 0 else 0
    
    print(f"\n{'='*70}")
    print(f"Resultados (EX - Execution Accuracy):")
    print(f"  Total de questões: {total}")
    print(f"  Corretas: {correct}")
    print(f"  Incorretas: {total - correct}")
    print(f"  Acurácia (EX): {accuracy:.2f}%")
    print(f"{'='*70}")
    print(f"\nCSV salvo em: {args.output}")

if __name__ == '__main__':
    main()

