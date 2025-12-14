#!/usr/bin/env python3
"""
Script interativo para Windows - Avaliar resultados do BIRD
"""
import os
import sys
import subprocess
import glob

def print_header():
    print("=" * 70)
    print("BIRD - Evaluation Tool (Windows)")
    print("=" * 70)
    print()

def find_prediction_files():
    """Encontra arquivos de predição disponíveis"""
    # Detecta diretório base (onde está exp_result/)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    exp_dir = os.path.join(base_dir, 'exp_result')
    
    predictions = []
    
    if not os.path.exists(exp_dir):
        print(f"[DEBUG] exp_result não encontrado em: {exp_dir}")
        return predictions
    
    # Procura por predict_*.json
    for root, dirs, files in os.walk(exp_dir):
        for file in files:
            if file.startswith('predict_') and file.endswith('.json'):
                rel_path = os.path.relpath(os.path.join(root, file), exp_dir)
                # Extrai dataset do nome do arquivo (predict_dev.json -> dev)
                dataset = file.replace('predict_', '').replace('.json', '').replace('_kg', '').replace('_cot', '')
                predictions.append({
                    'path': os.path.join(root, file),
                    'rel_path': rel_path,
                    'dataset': dataset,
                    'dir': root
                })
    
    return predictions

def select_predictions():
    """Permite usuário escolher quais predições avaliar"""
    predictions = find_prediction_files()
    
    if not predictions:
        print(f"ERRO: Nenhum arquivo de predição encontrado em {exp_dir}")
        print("Execute primeiro: python run/run_bird_windows.py")
        return None
    
    print("Arquivos de predição encontrados:")
    for i, pred in enumerate(predictions, 1):
        print(f"  {i}. {pred['rel_path']} (dataset: {pred['dataset']})")
    
    print(f"  {len(predictions) + 1}. Avaliar TODOS")
    
    while True:
        try:
            choice = input(f"\nEscolha (1-{len(predictions) + 1}) ou 'q' para sair: ").strip()
            if choice.lower() == 'q':
                return None
            
            idx = int(choice) - 1
            if idx == len(predictions):
                return predictions  # Todos
            elif 0 <= idx < len(predictions):
                return [predictions[idx]]  # Apenas um
            else:
                print(f"Escolha inválida. Digite um número entre 1 e {len(predictions) + 1}")
        except ValueError:
            print("Digite um número válido ou 'q' para sair")

def run_evaluation(pred_path, dataset, num_cpus=4):
    """Executa evaluation.py"""
    # Detecta diretório base
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    
    db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
    ground_truth_path = os.path.join(base_dir, 'data')
    diff_json_path = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    # Extrai diretório do arquivo de predição (normaliza para usar /)
    pred_dir = os.path.dirname(pred_path).replace('\\', '/') + '/'
    
    # Converte para caminhos relativos ao base_dir
    db_root_path_rel = os.path.relpath(db_root_path, base_dir).replace('\\', '/') + '/'
    ground_truth_path_rel = os.path.relpath(ground_truth_path, base_dir).replace('\\', '/') + '/'
    diff_json_path_rel = os.path.relpath(diff_json_path, base_dir).replace('\\', '/')
    
    cmd = [
        sys.executable, '-u', './src/evaluation.py',
        '--db_root_path', db_root_path_rel,
        '--predicted_sql_path', pred_dir,
        '--data_mode', dataset,
        '--ground_truth_path', ground_truth_path_rel,
        '--num_cpus', str(num_cpus),
        '--mode_gt', 'gt',
        '--mode_predict', 'gpt',
        '--diff_json_path', diff_json_path_rel,
        '--meta_time_out', '30.0'
    ]
    
    print(f"\n{'='*70}")
    print(f"Executando avaliação: {os.path.basename(pred_path)}")
    print(f"{'='*70}\n")
    
    result = subprocess.run(cmd, cwd=base_dir)
    return result.returncode == 0

def run_ves_evaluation(pred_path, dataset, num_cpus=4):
    """Executa evaluation_ves.py"""
    # Detecta diretório base
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    
    db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
    ground_truth_path = os.path.join(base_dir, 'data')
    diff_json_path = os.path.join(base_dir, 'data', f'{dataset}.json')
    
    pred_dir = os.path.dirname(pred_path).replace('\\', '/') + '/'
    
    # Converte para caminhos relativos ao base_dir
    db_root_path_rel = os.path.relpath(db_root_path, base_dir).replace('\\', '/') + '/'
    ground_truth_path_rel = os.path.relpath(ground_truth_path, base_dir).replace('\\', '/') + '/'
    diff_json_path_rel = os.path.relpath(diff_json_path, base_dir).replace('\\', '/')
    
    cmd = [
        sys.executable, '-u', './src/evaluation_ves.py',
        '--db_root_path', db_root_path_rel,
        '--predicted_sql_path', pred_dir,
        '--data_mode', dataset,
        '--ground_truth_path', ground_truth_path_rel,
        '--num_cpus', str(num_cpus),
        '--mode_gt', 'gt',
        '--mode_predict', 'gpt',
        '--diff_json_path', diff_json_path_rel,
        '--meta_time_out', '30.0'
    ]
    
    print(f"\n{'='*70}")
    print(f"Executando VES evaluation: {os.path.basename(pred_path)}")
    print(f"{'='*70}\n")
    
    result = subprocess.run(cmd, cwd=base_dir)
    return result.returncode == 0

def main():
    # Muda para o diretório correto (llm/)
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    os.chdir(base_dir)
    
    print_header()
    
    # Seleciona predições para avaliar
    predictions = select_predictions()
    if not predictions:
        print("Operação cancelada.")
        return
    
    # Pergunta tipo de avaliação
    print("\nTipo de avaliação:")
    print("  1. Execution Accuracy (EX) apenas")
    print("  2. Valid Efficiency Score (VES) apenas")
    print("  3. Ambos (EX + VES)")
    
    while True:
        choice = input("Escolha (1-3): ").strip()
        if choice in ['1', '2', '3']:
            break
        print("Escolha inválida. Digite 1, 2 ou 3")
    
    eval_ex = choice in ['1', '3']
    eval_ves = choice in ['2', '3']
    
    # Número de CPUs
    try:
        num_cpus = int(input("\nNúmero de CPUs para paralelização (padrão: 4): ").strip() or "4")
    except ValueError:
        num_cpus = 4
    
    print(f"\n{'='*70}")
    print("CONFIGURAÇÃO:")
    print(f"  Arquivos: {len(predictions)}")
    print(f"  Execution Accuracy: {'Sim' if eval_ex else 'Não'}")
    print(f"  VES: {'Sim' if eval_ves else 'Não'}")
    print(f"  CPUs: {num_cpus}")
    print(f"{'='*70}\n")
    
    confirm = input("Confirmar e executar? (s/n): ").strip().lower()
    if confirm != 's':
        print("Operação cancelada.")
        return
    
    # Executa avaliações
    results = []
    for pred in predictions:
        print(f"\n>>> Processando: {pred['rel_path']}")
        
        success_ex = True
        success_ves = True
        
        if eval_ex:
            success_ex = run_evaluation(pred['path'], pred['dataset'], num_cpus)
        
        if eval_ves:
            success_ves = run_ves_evaluation(pred['path'], pred['dataset'], num_cpus)
        
        results.append({
            'file': pred['rel_path'],
            'ex': success_ex,
            'ves': success_ves
        })
    
    # Resumo
    print("\n" + "="*70)
    print("RESUMO:")
    for res in results:
        status = "✓" if (res['ex'] and res['ves']) else "✗"
        print(f"  {status} {res['file']}")
    print("="*70)

if __name__ == '__main__':
    try:
        main()
        input("\nPressione Enter para sair...")
    except KeyboardInterrupt:
        print("\n\nOperação cancelada pelo usuário.")
        sys.exit(0)

