from time import sleep
from typing import Dict, List, Optional, Any, Union, Sequence
from app import mcp
from brain_mcp.client import brain_client
from brain_mcp.client import SimulationSettings, SimulationData
from config import load_config, save_config
from error_handler import handle_tool_error

@mcp.tool()
def create_simulation(
    type: str = "REGULAR",
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    decay: float = 0.0,
    neutralization: str = "NONE",
    truncation: float = 0.0,
    test_period: str = "P0Y0M",
    unit_handling: str = "VERIFY",
    nan_handling: str = "OFF",
    language: str = "FASTEXPR",
    visualization: bool = False,
    regular: Optional[str] = None,
    combo: Optional[str] = None,
    selection: Optional[str] = None,
    pasteurization: str = "ON",
    max_trade: str = "OFF",
    selection_handling: str = "POSITIVE",
    selection_limit: int = 1000,
    component_activation: str = "IS",
) -> Dict[str, Any]:
    """
    🚀 Create a new simulation on BRAIN platform.

    This tool creates and starts a simulation with your alpha code. Use this after you have your alpha formula ready.

    Args:
        type: Simulation type ("REGULAR" or "SUPER")
        instrument_type: Type of instruments (e.g., "EQUITY")
        region: Market region (e.g., "USA")
        universe: Universe of stocks (e.g., "TOP3000")
        delay: Data delay (0 or 1)
        decay: Decay value for the simulation
        neutralization: Neutralization method
        truncation: Truncation value
        test_period: Test period (e.g., "P0Y0M" for 1 year 6 months)
        unit_handling: Unit handling method
        nan_handling: NaN handling method
        language: Expression language (e.g., "FASTEXPR")
        visualization: Enable visualization
        regular: Regular simulation code (for REGULAR type)
        combo: Combo code (for SUPER type)
        selection: Selection code (for SUPER type)

    Returns:
        Simulation creation result with ID and location
    """
    try:
        settings = SimulationSettings(
            instrumentType=instrument_type,
            region=region,
            universe=universe,
            delay=delay,
            decay=decay,
            neutralization=neutralization,
            truncation=truncation,
            testPeriod=test_period,
            unitHandling=unit_handling,
            nanHandling=nan_handling,
            language=language,
            visualization=visualization,
            pasteurization=pasteurization,
            maxTrade=max_trade,
            selectionHandling=selection_handling,
            selectionLimit=selection_limit,
            componentActivation=component_activation,
        )

        sim_data = SimulationData(
            type=type,
            settings=settings,
            regular=regular,
            combo=combo,
            selection=selection
        )

        return brain_client.create_simulation(sim_data)
    except Exception as e:
        return handle_tool_error(e, context="create_simulation")

@mcp.tool()
def create_multi_simulation(
    alpha_expressions: List[str],
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    decay: float = 0.0,
    neutralization: str = "NONE",
    truncation: float = 0.0,
    test_period: str = "P0Y0M",
    unit_handling: str = "VERIFY",
    nan_handling: str = "OFF",
    language: str = "FASTEXPR",
    visualization: bool = False,
    pasteurization: str = "ON",
    max_trade: str = "OFF",
    wait_for_completion: bool = True,
) -> Dict[str, Any]:
    """
    🚀 Create multiple regular alpha simulations on BRAIN platform in a single request.

    This tool creates a multisimulation with multiple regular alpha expressions,
    waits for all simulations to complete, and returns detailed results for each alpha.

    ⏰ NOTE: Multisimulations can take 8+ minutes to complete. This tool will wait
    for the entire process and return comprehensive results.
    Call get_platform_setting_options to get the valid options for the simulation.
    Args:
        alpha_expressions: List of alpha expressions (2-8 expressions required)
        instrument_type: Type of instruments (default: "EQUITY")
        region: Market region (default: "USA")
        universe: Universe of stocks (default: "TOP3000")
        delay: Data delay (default: 1)
        decay: Decay value (default: 0.0)
        neutralization: Neutralization method (default: "NONE")
        truncation: Truncation value (default: 0.0)
        test_period: Test period (default: "P0Y0M")
        unit_handling: Unit handling method (default: "VERIFY")
        nan_handling: NaN handling method (default: "OFF")
        language: Expression language (default: "FASTEXPR")
        visualization: Enable visualization (default: False)
        pasteurization: Pasteurization setting (default: "ON")
        max_trade: Max trade setting (default: "OFF")
        wait_for_completion: If False, return the multisimulation ID immediately

    Returns:
        Dictionary containing multisimulation results and individual alpha details
    """
    try:
        # Validate input
        if len(alpha_expressions) < 2:
            return {"error": "At least 2 alpha expressions are required"}
        if len(alpha_expressions) > 8:
            return {"error": "Maximum 8 alpha expressions allowed per request"}

        # Create multisimulation data
        multisimulation_data = []
        for alpha_expr in alpha_expressions:
            simulation_item = {
                'type': 'REGULAR',
                'settings': {
                    'instrumentType': instrument_type,
                    'region': region,
                    'universe': universe,
                    'delay': delay,
                    'decay': decay,
                    'neutralization': neutralization,
                    'truncation': truncation,
                    'pasteurization': pasteurization,
                    'unitHandling': unit_handling,
                    'nanHandling': nan_handling,
                    'language': language,
                    'visualization': visualization,
                    'testPeriod': test_period,
                    'maxTrade': max_trade
                },
                'regular': alpha_expr
            }
            multisimulation_data.append(simulation_item)

        # Send multisimulation request
        response = brain_client.session.post(f"{brain_client.base_url}/simulations", json=multisimulation_data)

        if response.status_code != 201:
            return {"error": f"Failed to create multisimulation. Status: {response.status_code}"}

        # Get multisimulation location
        location = response.headers.get('Location', '')
        if not location:
            return {"error": "No location header in multisimulation response"}
        if location.startswith('/'):
            location = f"{brain_client.base_url}{location}"

        multisimulation_id = location.rstrip('/').split('/')[-1]
        if not wait_for_completion:
            return {
                "success": True,
                "status": "submitted",
                "message": "Multisimulation submitted; poll with check_multisimulation_status",
                "multisimulation_id": multisimulation_id,
                "multisimulation_location": location,
                "total_requested": len(alpha_expressions),
            }

        # Wait for children to appear and get results
        return _wait_for_multisimulation_completion(location, len(alpha_expressions))

    except Exception as e:
        return handle_tool_error(e, context="create_multi_simulation")

@mcp.tool()
def create_multiSim(
    alpha_expressions: List[str],
    instrument_type: str = "EQUITY",
    region: str = "USA",
    universe: str = "TOP3000",
    delay: int = 1,
    decay: float = 0.0,
    neutralization: str = "NONE",
    truncation: float = 0.0,
    test_period: str = "P0Y0M",
    unit_handling: str = "VERIFY",
    nan_handling: str = "OFF",
    language: str = "FASTEXPR",
    visualization: bool = False,
    pasteurization: str = "ON",
    max_trade: str = "OFF",
    wait_for_completion: bool = True,
) -> Dict[str, Any]:
    """
    创建批量Alpha模拟（create_multi_simulation的别名）。

    此工具与 create_multi_simulation 功能完全一致，仅作为别名存在，
    用于兼容工作流中的命名习惯。

    Args:
        alpha_expressions: Alpha表达式列表（需要2-8个）
        instrument_type: 工具类型
        region: 地区
        universe: 股票池
        delay: 数据延迟
        decay: 衰减值
        neutralization: 中性化方式
        truncation: 截断值
        test_period: 测试周期
        unit_handling: 单位处理方式
        nan_handling: NaN处理方式
        language: 表达式语言
        visualization: 是否启用可视化
        pasteurization: 巴氏消毒
        max_trade: 最大交易设置

    Returns:
        批量模拟结果
    """
    try:
        return create_multi_simulation(
            alpha_expressions=alpha_expressions,
            instrument_type=instrument_type,
            region=region,
            universe=universe,
            delay=delay,
            decay=decay,
            neutralization=neutralization,
            truncation=truncation,
            test_period=test_period,
            unit_handling=unit_handling,
            nan_handling=nan_handling,
            language=language,
            visualization=visualization,
            pasteurization=pasteurization,
            max_trade=max_trade,
            wait_for_completion=wait_for_completion,
        )
    except Exception as e:
        return handle_tool_error(e, context="create_multiSim")

@mcp.tool()
def run_selection(
    selection: str,
    instrument_type: str = "EQUITY",
    region: str = "USA",
    delay: int = 1,
    selection_limit: int = 1000,
    selection_handling: str = "POSITIVE",
) -> Dict[str, Any]:
    """
    🎯 Run a selection query to filter instruments.

    Args:
        selection: Selection criteria
        instrument_type: Type of instruments
        region: Geographic region
        delay: Delay setting
        selection_limit: Maximum number of results
        selection_handling: How to handle selection results

    Returns:
        Selection results
    """
    try:
        return brain_client.run_selection(
            selection, instrument_type, region, delay, selection_limit, selection_handling
        )
    except Exception as e:
        return handle_tool_error(e, context="run_selection")

@mcp.tool()
def check_multisimulation_status(simulation_id: str) -> Dict[str, Any]:
    """
    查询批量模拟（multisimulation）的当前状态。

    当 create_multiSim / create_multi_simulation 返回后，可使用此工具
    随时查询该 multisimulation 的实时进度。

    Args:
        simulation_id: 批量模拟的 ID（通常是 create_multiSim 返回的 multisimulation_id）

    Returns:
        包含以下字段的字典：
        - status: 模拟状态（如 "running"、"completed"、"failed"）
        - children: 子模拟列表
        - alpha_count: 已完成的 Alpha 数量
        - total_count: 总 Alpha 数量
    """
    try:
        simulation_url = (
            simulation_id if simulation_id.startswith("http")
            else f"{brain_client.base_url}/simulations/{simulation_id}"
        )
        response = brain_client.session.get(simulation_url)

        if response.status_code != 200:
            return {
                "error": f"Failed to get simulation status. HTTP {response.status_code}",
                "status": "unknown"
            }

        data = response.json()
        children = data.get('children', [])

        # 计算已完成和进行中的 Alpha 数量
        completed_count = 0
        failed_count = 0
        pending_count = 0

        for child_url in children:
            try:
                child_resp = brain_client.session.get(child_url)
                if child_resp.status_code == 200:
                    child_data = child_resp.json()
                    retry_after = child_resp.headers.get("Retry-After", 0)
                    if retry_after == 0 or retry_after == "0":
                        completed_count += 1
                    else:
                        pending_count += 1
                else:
                    failed_count += 1
            except Exception:
                pass

        return {
            "status": "completed" if (completed_count + failed_count) == len(children) and len(children) > 0 else "running",
            "simulation_id": simulation_id,
            "total_children": len(children),
            "completed": completed_count,
            "failed": failed_count,
            "pending": pending_count,
            "children": children,
            "raw": data
        }
    except Exception as e:
        return handle_tool_error(e, context="check_multisimulation_status")

@mcp.tool()
def get_multisimulation_result(simulation_id: str) -> Dict[str, Any]:
    """
    获取批量模拟（multisimulation）的完整结果。

    此工具会等待所有子模拟完成，然后收集每个 Alpha 的详细信息。
    适用于在批量模拟完成后统一获取结果。

    Args:
        simulation_id: 批量模拟的 ID

    Returns:
        包含所有 Alpha 结果的字典：
        - alpha_results: 每个 Alpha 的详情列表
        - total_count: 总数量
        - completed_count: 完成数量
        - failed_count: 失败数量
    """
    try:
        simulation_url = (
            simulation_id if simulation_id.startswith("http")
            else f"{brain_client.base_url}/simulations/{simulation_id}"
        )

        # 获取 multisimulation 信息
        response = brain_client.session.get(simulation_url)
        if response.status_code != 200:
            return {"error": f"Failed to get multisimulation. HTTP {response.status_code}"}

        data = response.json()
        children = data.get('children', [])

        if not children:
            return {
                "error": "No children found for this multisimulation. It may still be processing.",
                "simulation_id": simulation_id,
                "status": "processing"
            }

        # 处理每个 child 获取结果
        alpha_results = []
        for child_url in children:
            try:
                # 轮询等待该 Alpha 完成
                max_attempts = 100
                for _ in range(max_attempts):
                    child_resp = brain_client.session.get(child_url)
                    if child_resp.status_code == 200:
                        child_data = child_resp.json()
                        retry_after = child_resp.headers.get("Retry-After", 0)
                        if retry_after == 0 or retry_after == "0":
                            # 已完成
                            alpha_id = child_data.get("alpha")
                            if alpha_id:
                                # 获取 Alpha 详情
                                alpha_details = brain_client.session.get(f"{brain_client.base_url}/alphas/{alpha_id}")
                                if alpha_details.status_code == 200:
                                    alpha_results.append({
                                        "alpha_id": alpha_id,
                                        "location": child_url,
                                        "details": alpha_details.json()
                                    })
                                else:
                                    alpha_results.append({
                                        "alpha_id": alpha_id,
                                        "location": child_url,
                                        "error": f"Failed to get alpha details: {alpha_details.status_code}"
                                    })
                            else:
                                alpha_results.append({
                                    "location": child_url,
                                    "error": "No alpha ID found in completed simulation"
                                })
                            break
                        else:
                            sleep(float(retry_after))
                    else:
                        sleep(5)
                else:
                    alpha_results.append({
                        "location": child_url,
                        "error": "Alpha simulation did not complete within maximum attempts"
                    })
            except Exception as e:
                alpha_results.append({
                    "location": child_url,
                    "error": str(e)
                })

        completed = [r for r in alpha_results if "error" not in r]
        failed = [r for r in alpha_results if "error" in r]

        return {
            "success": True,
            "simulation_id": simulation_id,
            "total_count": len(children),
            "completed_count": len(completed),
            "failed_count": len(failed),
            "alpha_results": alpha_results
        }
    except Exception as e:
        return handle_tool_error(e, context="get_multisimulation_result")

def _wait_for_multisimulation_completion(location: str, expected_children: int) -> Dict[str, Any]:
    """Wait for multisimulation to complete and return results"""
    try:
        # Simple progress indicator for users
        print(f"Waiting for multisimulation to complete... (this may take several minutes)")
        print(f"Expected {expected_children} alpha simulations")
        print()
        # Wait for children to appear - much more tolerant for 8+ minute multisimulations
        children = []
        max_wait_attempts = 200  # Increased significantly for 8+ minute multisimulations
        wait_attempt = 0

        while wait_attempt < max_wait_attempts and len(children) == 0:
            wait_attempt += 1

            try:
                multisim_response = brain_client.session.get(location)
                if multisim_response.status_code == 200:
                    multisim_data = multisim_response.json()
                    children = multisim_data.get('children', [])

                    if children:
                        break
                    else:
                        # Wait before next attempt - use longer intervals for multisimulations
                        retry_after = multisim_response.headers.get("Retry-After", 5)
                        wait_time = float(retry_after)
                        sleep(wait_time)
                else:
                    sleep(5)
            except Exception as e:
                sleep(5)

        if not children:
            return {"error": f"Children did not appear within {max_wait_attempts} attempts (multisimulation may still be processing)"}

        # Process each child to get alpha results
        alpha_results = []
        for i, child_id in enumerate(children):
            try:
                # The children are full URLs, not just IDs
                child_url = child_id if child_id.startswith('http') else f"{brain_client.base_url}/simulations/{child_id}"

                # Wait for this alpha to complete - more tolerant timing
                finished = False
                max_alpha_attempts = 100  # Increased for longer alpha processing
                alpha_attempt = 0

                while not finished and alpha_attempt < max_alpha_attempts:
                    alpha_attempt += 1

                    try:
                        alpha_progress = brain_client.session.get(child_url)
                        if alpha_progress.status_code == 200:
                            alpha_data = alpha_progress.json()
                            retry_after = alpha_progress.headers.get("Retry-After", 0)

                            if retry_after == 0 or retry_after == "0":
                                finished = True
                                break
                            else:
                                wait_time = float(retry_after)
                                sleep(wait_time)
                        else:
                            sleep(5)
                    except Exception as e:
                        sleep(5)

                if finished:
                    # Get alpha details from the completed simulation
                    alpha_id = alpha_data.get("alpha")
                    if alpha_id:
                        # Now get the actual alpha details from the alpha endpoint
                        alpha_details = brain_client.session.get(f"{brain_client.base_url}/alphas/{alpha_id}")
                        if alpha_details.status_code == 200:
                            alpha_detail_data = alpha_details.json()
                            alpha_results.append({
                                'alpha_id': alpha_id,
                                'location': child_url,
                                'details': alpha_detail_data
                            })
                        else:
                            alpha_results.append({
                                'alpha_id': alpha_id,
                                'location': child_url,
                                'error': f'Failed to get alpha details: {alpha_details.status_code}'
                            })
                    else:
                        alpha_results.append({
                            'location': child_url,
                            'error': 'No alpha ID found in completed simulation'
                        })
                else:
                    alpha_results.append({
                        'location': child_url,
                        'error': f'Alpha simulation did not complete within {max_alpha_attempts} attempts'
                    })

            except Exception as e:
                alpha_results.append({
                    'location': f"child_{i+1}",
                    'error': str(e)
                })

        # Return comprehensive results
        print(f"Multisimulation completed! Retrieved {len(alpha_results)} alpha results")
        return {
            'success': True,
            'message': f'Successfully created {expected_children} regular alpha simulations',
            'total_requested': expected_children,
            'total_created': len(alpha_results),
            'multisimulation_id': location.split('/')[-1],
            'multisimulation_location': location,
            'alpha_results': alpha_results
        }

    except Exception as e:
        return handle_tool_error(e, context="_wait_for_multisimulation_completion")
