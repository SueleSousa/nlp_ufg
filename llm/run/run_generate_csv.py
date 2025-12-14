#!/usr/bin/env python3
"""
Script interativo para gerar CSV de avaliação BIRD
"""
import os
import sys
import subprocess

def print_header():
    print("=" * 70)
    print("BIRD - Gerar CSV de Avaliação")
    print("=" * 70)
    print()

def find_prediction_files():
    """Encontra arquivos de predição disponíveis"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    exp_dir = os.path.join(base_dir, 'exp_result')
    
    predictions = []
    
    if not os.path.exists(exp_dir):
        return predictions
    
    # Procura por predict_*.json
    for root, _, files in os.walk(exp_dir):
        for file in files:
            if file.startswith('predict_') and file.endswith('.json'):
                rel_path = os.path.relpath(os.path.join(root, file), exp_dir)
                dataset = file.replace('predict_', '').replace('.json', '').replace('_kg', '').replace('_cot', '')
                predictions.append({
                    'path': os.path.join(root, file),
                    'rel_path': rel_path,
                    'dataset': dataset,
                    'full_path': os.path.join(root, file)
                })
    
    return predictions

def select_prediction():
    """Permite usuário escolher arquivo de predição"""
    predictions = find_prediction_files()
    
    if not predictions:
        print("ERRO: Nenhum arquivo de predição encontrado em exp_result/")
        print("Execute primeiro: python run/run_bird_windows.py")
        return None
    
    print("Arquivos de predição encontrados:")
    for i, pred in enumerate(predictions, 1):
        print(f"  {i}. {pred['rel_path']} (dataset: {pred['dataset']})")
    
    while True:
        try:
            choice = input(f"\nEscolha (1-{len(predictions)}) ou 'q' para sair: ").strip()
            if choice.lower() == 'q':
                return None
            
            idx = int(choice) - 1
            if 0 <= idx < len(predictions):
                return predictions[idx]
            else:
                print(f"Escolha inválida. Digite um número entre 1 e {len(predictions)}")
        except ValueError:
            print("Digite um número válido ou 'q' para sair")

def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.dirname(script_dir)  # Volta um nível (de run/ para llm/)
    exp_dir = os.path.join(base_dir, 'exp_result')
    os.chdir(base_dir)
    
    print_header()
    
    # Seleciona arquivo de predição
    prediction = select_prediction()
    if not prediction:
        print("Operação cancelada.")
        return
    
    # Caminhos padrão
    predicted_path = prediction['full_path']
    
    # Detecta qual arquivo de dados originais usar baseado no dataset
    dataset_name = prediction['dataset']
    if dataset_name == 'dev_pt':
        original_data_path = os.path.join(base_dir, 'data', 'dev_pt.json')
    else:
        original_data_path = os.path.join(base_dir, 'data', 'dev.json')
    
    gold_sql_path = os.path.join(base_dir, 'data', 'dev_gold.sql')
    db_root_path = os.path.join(base_dir, 'data', 'dev_databases')
    
    # Verifica se arquivos existem
    if not os.path.exists(original_data_path):
        print(f"ERRO: Arquivo não encontrado: {original_data_path}")
        return
    
    if not os.path.exists(gold_sql_path):
        print(f"AVISO: Arquivo não encontrado: {gold_sql_path}")
        print("Continuando sem gold_sql...")
        gold_sql_path = ""
    
    # Nome do arquivo de saída baseado no arquivo de predição
    pred_dir = os.path.dirname(predicted_path)
    pred_name = os.path.basename(pred_dir) if pred_dir != exp_dir else 'root'
    if pred_name == 'exp_result':
        pred_name = 'root'
    
    output_filename = f"results_{pred_name}_{prediction['dataset']}.csv"
    output_path = os.path.join(base_dir, 'exp_result', output_filename)
    
    print(f"\n{'='*70}")
    print("CONFIGURAÇÃO:")
    print(f"  Arquivo de predição: {prediction['rel_path']}")
    print(f"  Dataset original: {original_data_path}")
    print(f"  Gold SQL: {gold_sql_path}")
    print(f"  Bancos de dados: {db_root_path}")
    print(f"  Arquivo de saída: {output_filename}")
    print(f"{'='*70}\n")
    
    # Pergunta número de CPUs
    try:
        num_cpus = int(input("Número de CPUs para paralelização (padrão: 4): ").strip() or "4")
    except ValueError:
        num_cpus = 4
    
    # Pergunta timeout
    try:
        timeout = float(input("Timeout para execução SQL em segundos (padrão: 30.0): ").strip() or "30.0")
    except ValueError:
        timeout = 30.0
    
    confirm = input("\nConfirmar e gerar CSV? (s/n): ").strip().lower()
    if confirm != 's':
        print("Operação cancelada.")
        return
    
    # Monta comando
    cmd = [
        sys.executable, '-u', './src/generate_csv.py',
        '--predicted_path', predicted_path,
        '--original_data', original_data_path,
        '--gold_sql', gold_sql_path,
        '--db_root_path', db_root_path,
        '--output', output_path,
        '--timeout', str(timeout),
        '--num_cpus', str(num_cpus)
    ]
    
    print(f"\n{'='*70}")
    print("Gerando CSV...")
    print(f"{'='*70}\n")
    
    result = subprocess.run(cmd, cwd=base_dir, check=False)
    
    if result.returncode == 0:
        print(f"\n{'='*70}")
        print("✓ CSV gerado com sucesso!")
        print(f"  Arquivo: {output_path}")
        print(f"{'='*70}")
    else:
        print(f"\n{'='*70}")
        print("✗ Erro ao gerar CSV")
        print(f"{'='*70}")

if __name__ == '__main__':
    try:
        main()
        input("\nPressione Enter para sair...")
    except KeyboardInterrupt:
        print("\n\nOperação cancelada pelo usuário.")
        sys.exit(0)

